"""Two-T4 QLoRA entry point. Imported CPU helpers never load/train a model."""
import argparse
from functools import partial
import hashlib
import json
import math
import os
from pathlib import Path
import time


def rank_device(env):
    try:
        world, local, rank = (int(env[key]) for key in ('WORLD_SIZE', 'LOCAL_RANK', 'RANK'))
    except (KeyError, ValueError) as exc:
        raise ValueError('Launch with torchrun --nproc_per_node=2') from exc
    if world != 2 or local not in (0, 1) or rank != local:
        raise ValueError('This notebook requires exactly two ranks on one machine')
    return local


def experiment_binding(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def deadline_reached(start, now, budget):
    return now - start >= budget


def safe_metrics(value):
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: safe_metrics(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe_metrics(item) for item in value]
    return value


def shared_deadline(torch, dist, rank, start, now, budget):
    flag = torch.tensor(int(deadline_reached(start, now, budget)), device=f'cuda:{rank}')
    dist.all_reduce(flag, op=dist.ReduceOp.MAX)
    return bool(flag.item())


def trainer_options(output, config):
    return dict(output_dir=str(output), num_train_epochs=config['epochs'],
                learning_rate=config['learning_rate'], seed=config['seed'], data_seed=config['seed'],
                per_device_train_batch_size=1, per_device_eval_batch_size=1,
                gradient_accumulation_steps=8, fp16=True, bf16=False,
                gradient_checkpointing=True, gradient_checkpointing_kwargs={'use_reentrant': False},
                optim='adamw_8bit', lr_scheduler_type='linear', warmup_steps=0.05,
                weight_decay=0.01, max_grad_norm=0.3, logging_steps=1,
                logging_nan_inf_filter=False, eval_strategy='steps', eval_steps=10,
                save_strategy='steps', save_steps=10, save_total_limit=3,
                save_only_model=False,
                load_best_model_at_end=True, metric_for_best_model='eval_loss', greater_is_better=False,
                ddp_find_unused_parameters=False, ddp_broadcast_buffers=False, ddp_backend='nccl',
                ddp_timeout=600, dataloader_num_workers=0, dataloader_pin_memory=True,
                remove_unused_columns=False, prediction_loss_only=True, report_to='none',
                push_to_hub=False, ignore_data_skip=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding='utf-8'))
    rank = rank_device(os.environ)
    import torch
    import torch.distributed as dist
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig, Trainer, TrainerCallback, TrainingArguments, set_seed
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from training.training_format import collate_examples, load_pinned_tokenizer
    from training.kaggle.debugging_checkpoint import seal_checkpoint, verify_checkpoint, write_json

    if torch.cuda.device_count() != 2:
        raise ValueError('Deux GPUs doivent être visibles dans chaque processus')
    torch.cuda.set_device(rank)
    set_seed(cfg['experiment']['seed'])
    output = Path(cfg['output'])
    binding = experiment_binding(cfg['experiment'])
    if cfg['resume']:
        verify_checkpoint(cfg['resume'], binding)
    tokenizer = load_pinned_tokenizer(cfg['tokenizer_dir'], cfg['tokenizer_hashes'])
    datasets = {split: json.loads(Path(cfg['prepared'][split]).read_text(encoding='utf-8'))
                for split in ('train', 'validation')}
    for split, items in datasets.items():
        if experiment_binding(items) != cfg['experiment']['encoded_hashes'][split]:
            raise ValueError('Encoded input hash mismatch')

    quantization = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
                                     bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16)
    model = AutoModelForCausalLM.from_pretrained(cfg['model_dir'], local_files_only=True,
                trust_remote_code=False, quantization_config=quantization, device_map={'': rank},
                dtype=torch.float16, attn_implementation='sdpa', low_cpu_mem_usage=True)
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True,
                                            gradient_checkpointing_kwargs={'use_reentrant': False})
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
                    bias='none', task_type='CAUSAL_LM', target_modules=[
                        'q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj']))
    if any(parameter.requires_grad and 'lora_' not in name for name, parameter in model.named_parameters()):
        raise ValueError('Base model must remain frozen')
    training_args = TrainingArguments(**trainer_options(output, cfg['experiment']))
    if training_args.world_size != 2 or training_args.process_index != rank:
        raise ValueError('Trainer did not initialize two-rank DDP')

    class SafetyCallback(TrainerCallback):
        def __init__(self):
            self.deadline_stop = False

        def on_step_end(self, args, state, control, **kwargs):
            if shared_deadline(torch, dist, rank, cfg['notebook_started'], time.time(),
                               cfg['session_budget_seconds']):
                self.deadline_stop = True
                control.should_training_stop = True
                control.should_save = control.should_evaluate = True
            if state.global_step == 1 or state.global_step >= state.max_steps:
                control.should_save = True
            return control

        def on_epoch_end(self, args, state, control, **kwargs):
            control.should_save = control.should_evaluate = True
            return control

        def on_save(self, args, state, control, **kwargs):
            # Trainer has written optimizer/scaler/state and each rank's RNG before this hook.
            dist.barrier()
            failure = [None]
            if rank == 0:
                try:
                    seal_checkpoint(output / f'checkpoint-{state.global_step}', binding)
                except Exception as exc:
                    failure[0] = repr(exc)
            dist.broadcast_object_list(failure, src=0)
            if failure[0]:
                raise RuntimeError('Checkpoint incomplet: ' + failure[0])
            return control

        def on_log(self, args, state, control, logs=None, **kwargs):
            if rank == 0 and logs:
                item = {'step': state.global_step, 'epoch': state.epoch, **logs}
                with (output / 'metrics.jsonl').open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(safe_metrics(item), ensure_ascii=False, allow_nan=False) + '\n')
                    stream.flush()
            return control

    callback = SafetyCallback()
    trainer = Trainer(model=model, args=training_args, train_dataset=datasets['train'],
                      eval_dataset=datasets['validation'], processing_class=tokenizer,
                      data_collator=partial(collate_examples, pad_token_id=tokenizer.pad_token_id),
                      callbacks=[callback])
    # Per-rank evidence confirms both devices actually participate in the run.
    write_json(output / f'rank-{rank}.json', {'rank': rank, 'world_size': training_args.world_size,
               'gpu': torch.cuda.get_device_name(rank), 'binding': binding,
               'trainable_parameters': sum(p.numel() for p in model.parameters() if p.requires_grad)})
    if not cfg['resume']:
        initial = trainer.evaluate(metric_key_prefix='initial_validation')
        if rank == 0:
            write_json(output / 'initial-validation.json', safe_metrics(initial))
    if shared_deadline(torch, dist, rank, cfg['notebook_started'], time.time(), cfg['session_budget_seconds']):
        if rank == 0:
            write_json(output / 'training-result.json', {'status': 'deadline_before_training', 'training_executed': False})
        dist.barrier()
        return

    torch.cuda.reset_peak_memory_stats(rank)
    from training.resource_probe import measure_training
    with measure_training(output / f'resources-rank-{rank}.json', torch_module=torch,
            label='actual QLoRA-DDP training phase', metadata={'experiment_binding': binding, 'rank': rank,
            'world_size': training_args.world_size}) as resource_measurement:
        result = trainer.train(resume_from_checkpoint=cfg['resume'] or None)
    # The last full checkpoint was saved BEFORE Trainer restored the best model.
    # Never overwrite that full state with best-model weights + latest optimizer.
    trainer.save_model(str(output / 'best-adapter'))
    dist.barrier()
    write_json(output / f'gpu-memory-rank-{rank}.json', {
        'peak_allocated_gib': torch.cuda.max_memory_allocated(rank) / 2**30,
        'peak_reserved_gib': torch.cuda.max_memory_reserved(rank) / 2**30})
    if rank == 0:
        write_json(output / 'training-result.json', {
            'status': 'paused_at_deadline' if callback.deadline_stop else 'completed',
            'training_executed': True, 'global_step': trainer.state.global_step,
            'epoch': trainer.state.epoch, 'best_validation_loss': trainer.state.best_metric,
            'best_checkpoint': trainer.state.best_model_checkpoint, 'metrics': safe_metrics(result.metrics),
            'semantic_quality_evaluated': False, 'test_used': False, 'binding': binding})
    dist.barrier()
    dist.destroy_process_group()


if __name__ == '__main__':
    main()
