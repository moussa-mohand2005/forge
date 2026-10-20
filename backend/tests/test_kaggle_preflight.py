import json
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_cpu_probe_does_not_claim_gpu_or_training_readiness():
    from training.kaggle.preflight import inspect_environment
    torch=SimpleNamespace(__version__='test-cpu',version=SimpleNamespace(cuda=None),
                          cuda=SimpleNamespace(is_available=lambda:False))
    report=inspect_environment(torch)
    assert report['gpu_available'] is False
    assert report['gpus']==[] and report['training_approved'] is False
    assert 'cuda_gpu_unavailable' in report['blockers']


def test_cuda_probe_reports_each_gpu_without_combining_vram():
    from training.kaggle.preflight import inspect_environment
    cuda=SimpleNamespace(is_available=lambda:True,device_count=lambda:2,
                         get_device_properties=lambda i:SimpleNamespace(name='T4',total_memory=16*1024**3,major=7,minor=5))
    report=inspect_environment(SimpleNamespace(__version__='test',version=SimpleNamespace(cuda='test-cuda'),cuda=cuda))
    assert len(report['gpus'])==2
    assert all(g['total_vram_gib']==16.0 for g in report['gpus'])
    assert report['training_approved'] is False
    assert report['gpu_memory_is_per_device'] is True


def test_report_refuses_overwrite(tmp_path):
    from training.kaggle.preflight import write_report
    path=tmp_path/'report.json';write_report({'training_approved':False},path)
    with pytest.raises(FileExistsError):write_report({'training_approved':True},path)
    assert json.loads(path.read_text())=={'training_approved':False}


def test_generated_notebook_runs_offline_without_training_or_installing(tmp_path,monkeypatch):
    from training.kaggle.build_preflight_notebook import build_notebook
    notebook=build_notebook()
    import nbformat
    nbformat.validate(notebook)
    monkeypatch.chdir(tmp_path)
    cells=[c for c in notebook.cells if c.cell_type=='code']
    assert len(cells)==1
    exec(compile(cells[0].source,'kaggle-preflight-cell','exec'),{'__name__':'__main__'})
    report=json.loads((tmp_path/'kaggle-preflight-report.json').read_text())
    assert report['training_approved'] is False
    assert report['model_downloaded'] is False
    assert report['training_executed'] is False
    assert report['packages_installed'] is False
