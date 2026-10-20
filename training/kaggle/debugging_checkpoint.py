"""Full-state checkpoint integrity. Only resume your own trusted Kaggle outputs."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, value):
    import os
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def required_files(world_size=2, require_scaler=True):
    names = {'adapter_config.json', 'adapter_model.safetensors', 'optimizer.pt',
             'scheduler.pt', 'trainer_state.json'}
    names.update(f'rng_state_{rank}.pth' for rank in range(world_size))
    if require_scaler:
        names.add('scaler.pt')
    return names


def _inventory(path):
    files = {}
    if path.is_symlink():
        raise ValueError('Checkpoint links are unsupported')
    for item in path.iterdir():
        if item.name == 'complete.json':
            continue
        if item.is_symlink() or not item.is_file():
            raise ValueError('Checkpoint must contain only regular top-level files')
        files[item.name] = digest(item)
    return files


def seal_checkpoint(path, binding, world_size=2, require_scaler=True):
    path = Path(path)
    files = _inventory(path)
    if not required_files(world_size, require_scaler) <= files.keys():
        raise ValueError('Incomplete optimizer/scheduler/scaler/RNG/adapter state')
    state = json.loads((path / 'trainer_state.json').read_text(encoding='utf-8'))
    step = state['global_step']
    if type(step) is not int or step < 1 or path.name != f'checkpoint-{step}':
        raise ValueError('Invalid checkpoint step')
    marker = {'binding': binding, 'step': step, 'world_size': world_size,
              'require_scaler': require_scaler, 'files': files}
    write_json(path / 'complete.json', marker)
    return marker


def verify_checkpoint(path, binding):
    path = Path(path)
    marker = json.loads((path / 'complete.json').read_text(encoding='utf-8'))
    if marker.get('binding') != binding or marker.get('world_size') != 2 or marker.get('require_scaler') is not True:
        raise ValueError('Incompatible checkpoint binding/runtime')
    for name in marker.get('files', {}):
        if Path(name).name != name or any(c in name for c in '/\\:') or name in ('.', '..'):
            raise ValueError('Unsafe checkpoint member')
    actual = _inventory(path)
    if actual != marker['files'] or not required_files() <= actual.keys():
        raise ValueError('Checkpoint file hash/inventory mismatch')
    state = json.loads((path / 'trainer_state.json').read_text(encoding='utf-8'))
    if state['global_step'] != marker['step'] or path.name != f"checkpoint-{marker['step']}":
        raise ValueError('Checkpoint step mismatch')
    return marker


def find_resume(roots, binding):
    candidates = []
    for root in roots:
        for marker_path in Path(root).rglob('complete.json'):
            if not marker_path.parent.name.startswith('checkpoint-'):
                continue
            marker = json.loads(marker_path.read_text(encoding='utf-8'))
            if marker.get('binding') != binding:
                continue
            verified = verify_checkpoint(marker_path.parent, binding)
            candidates.append((verified['step'], marker_path.parent, verified))
    if not candidates:
        return None
    highest = max(item[0] for item in candidates)
    finalists = [item for item in candidates if item[0] == highest]
    if any(item[2]['files'] != finalists[0][2]['files'] for item in finalists):
        raise ValueError('Ambiguous checkpoints at the same step; attach only the intended prior run')
    return sorted(finalists, key=lambda item: str(item[1]))[0][1]


def restore_checkpoint(source, output, binding):
    source, output = Path(source), Path(output)
    expected = verify_checkpoint(source, binding)
    output.mkdir(parents=True, exist_ok=True)
    target = output / source.name
    if target.exists():
        if verify_checkpoint(target, binding) != expected:
            raise FileExistsError(target)
        return target
    with tempfile.TemporaryDirectory(prefix='.restore-', dir=output) as temporary:
        staging = Path(temporary) / source.name
        shutil.copytree(source, staging)
        if verify_checkpoint(staging, binding) != expected:
            raise ValueError('Checkpoint changed during copy')
        staging.rename(target)
    return target
