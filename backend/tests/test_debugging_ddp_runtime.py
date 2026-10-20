import pytest


@pytest.mark.parametrize('rank',[0,1])
def test_each_process_loads_its_own_gpu(rank):
    from training.kaggle.train_debugging_ddp import rank_device
    assert rank_device({'WORLD_SIZE':'2','LOCAL_RANK':str(rank),'RANK':str(rank)})==rank


@pytest.mark.parametrize('env',[{}, {'WORLD_SIZE':'1','LOCAL_RANK':'0','RANK':'0'},
                               {'WORLD_SIZE':'2','LOCAL_RANK':'2','RANK':'0'},
                               {'WORLD_SIZE':'2','LOCAL_RANK':'0','RANK':'1'}])
def test_wrong_launch_is_rejected_instead_of_silent_single_gpu(env):
    from training.kaggle.train_debugging_ddp import rank_device
    with pytest.raises(ValueError):rank_device(env)


def test_arguments_save_full_resume_state_and_never_use_test():
    from training.kaggle.train_debugging_ddp import trainer_options
    args=trainer_options('/output',{'epochs':1,'learning_rate':.0001,'seed':42})
    assert args['fp16'] is True and args['bf16'] is False
    assert args['save_only_model'] is False and args['push_to_hub'] is False
    assert args['ddp_find_unused_parameters'] is False
    assert args['per_device_train_batch_size']==1
    assert args['gradient_accumulation_steps']==8
    assert args['ignore_data_skip'] is False
    assert args['eval_strategy']=='steps' and args['save_steps']==10


def test_deadline_is_counted_from_notebook_start_not_training_start():
    from training.kaggle.train_debugging_ddp import deadline_reached
    assert deadline_reached(100,100+9*3600-1,9*3600) is False
    assert deadline_reached(100,100+9*3600,9*3600) is True


def test_binding_changes_for_training_or_data_change_but_not_cache_path():
    from training.kaggle.train_debugging_ddp import experiment_binding
    common={'epochs':1,'model_revision':'r','data_hash':'a'}
    assert experiment_binding(common)==experiment_binding(dict(common))
    assert experiment_binding(common)!=experiment_binding({**common,'data_hash':'b'})


def test_options_construct_with_pinned_v5_training_arguments_contract():
    from training.kaggle.train_debugging_ddp import trainer_options
    # v5.16.1 removed these kwargs; warmup_steps accepts a ratio as a float.
    # Exercise the constructor boundary, rather than looking at the script text.
    def constructor(*, warmup_steps=0, **kwargs):
        removed={'warmup_ratio','save_safetensors','overwrite_output_dir'} & kwargs.keys()
        if removed:raise TypeError('Unsupported v5 arguments: '+str(sorted(removed)))
        return warmup_steps
    assert constructor(**trainer_options('/output',{'epochs':1,'learning_rate':1e-4,'seed':42}))==.05


def test_nonfinite_metrics_are_recorded_without_breaking_checkpoint_logging():
    import json
    from training.kaggle.train_debugging_ddp import safe_metrics
    result = safe_metrics({'loss': 1.2, 'grad_norm': float('inf'), 'nested': [float('nan')]})
    assert result == {'loss': 1.2, 'grad_norm': 'inf', 'nested': ['nan']}
    json.dumps(result, allow_nan=False)


def test_deadline_branch_uses_all_rank_expiry():
    from training.kaggle.train_debugging_ddp import shared_deadline
    class Flag:
        def __init__(self, value): self.value = value
        def item(self): return self.value
    class Torch:
        @staticmethod
        def tensor(value, device): return Flag(value)
    class Distributed:
        class ReduceOp: MAX = 'max'
        @staticmethod
        def all_reduce(flag, op): flag.value = 1  # Other rank expired.
    assert shared_deadline(Torch, Distributed, 0, 100, 101, 10) is True
