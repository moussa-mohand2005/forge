"""Offline, read-only runtime probe; no installs, downloads or model execution."""
import importlib.metadata
import json
import platform
import shutil
from pathlib import Path


def inspect_environment(torch_module):
    packages={}
    for name in ('torch','transformers','tokenizers','unsloth','peft','trl','datasets','accelerate','bitsandbytes','safetensors'):
        try:packages[name]=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:packages[name]=None
    report={'version':1,'python':platform.python_version(),'os':platform.system(),
            'packages':packages,'gpu_available':False,'gpus':[],
            'gpu_memory_is_per_device':True,'disk_free_gib':round(shutil.disk_usage(Path.cwd()).free/1024**3,2),
            'training_approved':False,'training_executed':False,'model_downloaded':False,'packages_installed':False,
            'blockers':[],
            'scope':'Hardware/package inventory only; no model-load, gradient, memory-peak or training smoke test.'}
    if torch_module is None:
        report['blockers'].append('torch_unavailable')
    else:
        report['torch_runtime_version']=torch_module.__version__
        report['cuda_runtime_version']=torch_module.version.cuda
        report['gpu_available']=bool(torch_module.cuda.is_available())
        if report['gpu_available']:
            for i in range(torch_module.cuda.device_count()):
                props=torch_module.cuda.get_device_properties(i)
                report['gpus'].append({'index':i,'name':props.name,'total_vram_gib':round(props.total_memory/1024**3,2),
                                       'compute_capability':f'{props.major}.{props.minor}'})
    if not report['gpu_available']:report['blockers'].append('cuda_gpu_unavailable')
    return report


def write_report(report,path):
    with Path(path).open('x',encoding='utf-8') as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)


if __name__=='__main__':
    try:
        import torch
    except ImportError:
        torch=None
    result=inspect_environment(torch)
    write_report(result,Path.cwd()/'kaggle-preflight-report.json')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    print('Saved kaggle-preflight-report.json. No training started. Send this file back for environment configuration.')
