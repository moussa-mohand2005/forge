import ast
from pathlib import Path

import nbformat


def test_notebook_is_self_contained_and_all_python_cells_compile(tmp_path,monkeypatch):
    from training.kaggle.build_debugging_notebook import build_notebook
    nb=build_notebook();nbformat.validate(nb)
    cells={cell.metadata.get('forge_stage'):cell.source for cell in nb.cells if cell.cell_type=='code'}
    assert set(cells)=={'configuration','installation','sources','preparation','launch','results'}
    for source in cells.values():ast.parse(source)
    monkeypatch.setenv('FORGE_CODE_DIR',str(tmp_path/'code'))
    namespace={}
    exec(cells['sources'],namespace)
    root=Path(namespace['CODE_DIR'])
    for relative in ('training/eligibility.py','training/training_format.py',
                     'training/kaggle/debugging_data.py','training/kaggle/debugging_checkpoint.py',
                     'training/kaggle/train_debugging_ddp.py'):
        actual=(root/relative).read_text(encoding='utf-8')
        expected=(Path(__file__).resolve().parents[2]/relative).read_text(encoding='utf-8')
        assert actual==expected


def test_launcher_uses_two_processes_and_a_fresh_python_interpreter():
    from training.kaggle.build_debugging_notebook import launch_command
    assert launch_command('/python','/config.json')==[
        '/python','-m','torch.distributed.run','--standalone','--nnodes=1',
        '--nproc_per_node=2','--module','training.kaggle.train_debugging_ddp','--config','/config.json']


def test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers(tmp_path):
    import json, os, sys
    from training.kaggle.build_debugging_notebook import build_notebook
    from training.kaggle.debugging_checkpoint import required_files, seal_checkpoint
    from training.kaggle.train_debugging_ddp import experiment_binding
    output = tmp_path / 'output'; output.mkdir()
    checkpoint = output / 'checkpoint-1'; checkpoint.mkdir()
    for name in required_files(): (checkpoint / name).write_bytes(b'fixture')
    (checkpoint / 'trainer_state.json').write_text(json.dumps({'global_step': 1, 'best_model_checkpoint': None}))
    experiment = {'epochs': 1, 'seed': 42}
    seal_checkpoint(checkpoint, experiment_binding(experiment))
    config = output / 'configuration.json'
    config.write_text(json.dumps({'experiment': experiment, 'resume': None}))
    cells = {c.metadata.get('forge_stage'): c.source for c in build_notebook().cells if c.cell_type == 'code'}
    namespace = {'OUTPUT': output, 'INPUT_ROOT': tmp_path / 'input', 'CONFIG_PATH': config,
                 'CODE_DIR': tmp_path, 'os': os, 'sys': sys, 'json': json}
    exec(cells['launch'].split('if time.time() - NOTEBOOK_STARTED')[0], namespace)
    assert json.loads(config.read_text())['resume'] == str(checkpoint)
    assert json.loads(config.read_text())['experiment'] == experiment
    assert namespace['environment']['PYTORCH_ALLOC_CONF'] == 'expandable_segments:True'
    assert namespace['environment']['PYTORCH_CUDA_ALLOC_CONF'] == 'expandable_segments:True'
