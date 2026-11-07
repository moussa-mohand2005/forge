"""Stage approved changes before writing, and retain originals for recovery."""
import hashlib
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.errors import SafeAPIError
from app.audit import audited_mutation
from app.workspace_files import MAX_BYTES, read_file, target_path


@audited_mutation('workspace.proposal_apply')
def apply_approved_changes(root: Path, changes: list, write_lock) -> dict:
    backup_root = root / '.forge-backups' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    staged = []
    applied = []
    paths = set()

    def unchanged(target, change):
        if change.expected_version is None:
            if target.exists():
                raise SafeAPIError(409, 'file_changed', f'{change.path} already exists. Request a fresh proposal.')
        elif not target.is_file() or read_file(root, change.path)['version'] != change.expected_version:
            raise SafeAPIError(409, 'file_changed', f'{change.path} changed. Request a fresh proposal.')

    with write_lock:
        try:
            for change in changes:
                target = target_path(root, change.path)
                identity = os.path.normcase(str(target))
                if identity in paths:
                    raise SafeAPIError(400, 'duplicate_path', 'A proposal may change each file only once.')
                paths.add(identity)
                data = change.content.encode('utf-8')
                if len(data) > MAX_BYTES:
                    raise SafeAPIError(413, 'file_too_large', 'A proposed file exceeds the editable file limit.')
                unchanged(target, change)
                staged.append({'target': target, 'change': change, 'data': data, 'temporary': None, 'backup': None})
            for item in staged:
                target = item['target']
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_name(f'.forge-{uuid4().hex}.tmp')
                item['temporary'] = temporary
                temporary.write_bytes(item['data'])
                if item['change'].expected_version is not None:
                    backup = backup_root / item['change'].path
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, backup)
                    if hashlib.sha256(backup.read_bytes()).hexdigest() != item['change'].expected_version:
                        raise SafeAPIError(409, 'file_changed', 'A file changed while preparing its backup.')
                    item['backup'] = backup
            for item in staged:
                target = target_path(root, item['change'].path)
                unchanged(target, item['change'])
                if item['change'].expected_version is None:
                    # Hard-link creation cannot overwrite a newly appeared file.
                    os.link(item['temporary'], target)
                else:
                    item['temporary'].replace(target)
                applied.append(item)
        except Exception as exc:
            recovery = []
            for item in reversed(applied):
                try:
                    target = target_path(root, item['change'].path)
                    if target.read_bytes() != item['data']:
                        recovery.append(item['change'].path)
                        continue
                    if item['backup']:
                        temporary = item['temporary']
                        shutil.copy2(item['backup'], temporary)
                        temporary.replace(target)
                    else:
                        target.unlink()
                except OSError:
                    recovery.append(item['change'].path)
                except SafeAPIError:
                    recovery.append(item['change'].path)
            if recovery:
                raise SafeAPIError(409, 'proposal_recovery_required', f'Some files changed during recovery. Review the project and .forge-backups/{backup_root.name}.') from exc
            if isinstance(exc, SafeAPIError):
                raise
            raise SafeAPIError(409, 'proposal_not_applied', 'The changes could not be applied. Previous writes were rolled back; check permissions and request a fresh proposal.') from exc
        finally:
            for item in staged:
                if item['temporary']:
                    try:
                        item['temporary'].unlink(missing_ok=True)
                    except OSError:
                        pass
    return {'applied': [item['change'].path for item in applied],
            'backup_path': str(backup_root) if backup_root.exists() else None}
