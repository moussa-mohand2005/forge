"""Bounded filesystem access shared by saved projects and live updates."""
import hashlib
import heapq
import codecs
import os
import re
import time
from pathlib import Path

from app.errors import SafeAPIError

SKIP = {'.git', 'node_modules', 'dist', 'build', '__pycache__', '.venv', 'venv',
        '.venv-pipelines', '.pytest_cache', '.ssh', '.aws'}
MAX_BYTES = 250_000

MEDIA_TYPES = {
    '.png': ('image', 'image/png'), '.jpg': ('image', 'image/jpeg'), '.jpeg': ('image', 'image/jpeg'),
    '.gif': ('image', 'image/gif'), '.webp': ('image', 'image/webp'), '.ico': ('image', 'image/x-icon'),
    '.svg': ('image', 'image/svg+xml'), '.bmp': ('image', 'image/bmp'), '.avif': ('image', 'image/avif'),
    '.pdf': ('pdf', 'application/pdf'), '.mp3': ('audio', 'audio/mpeg'), '.wav': ('audio', 'audio/wav'),
    '.ogg': ('audio', 'audio/ogg'), '.m4a': ('audio', 'audio/mp4'), '.flac': ('audio', 'audio/flac'),
    '.mp4': ('video', 'video/mp4'), '.webm': ('video', 'video/webm'), '.mov': ('video', 'video/quicktime'),
}


def preview_file(root: Path, path: str, offset: int = 0) -> dict:
    target = target_path(root, path)
    if not target.is_file():
        raise SafeAPIError(404, 'file_missing', 'File no longer exists.')
    stat = target.stat()
    kind, mime = MEDIA_TYPES.get(target.suffix.lower(), ('binary', 'application/octet-stream'))
    result = {'path': path, 'content': '', 'version': f'{stat.st_mtime_ns}:{stat.st_size}',
              'size': stat.st_size, 'kind': kind, 'mime': mime, 'editable': False, 'next_offset': None}
    if kind != 'binary':
        return result
    with target.open('rb') as stream:
        sample = stream.read(8192)
        if b'\x00' in sample:
            return result
        try:
            codecs.getincrementaldecoder('utf-8')().decode(sample, final=False)
        except UnicodeDecodeError:
            return result
        stream.seek(offset)
        data = stream.read(64_000 if stat.st_size > MAX_BYTES else MAX_BYTES + 1)
    try:
        decoder = codecs.getincrementaldecoder('utf-8')()
        content = decoder.decode(data, final=offset + len(data) >= stat.st_size)
        consumed = len(data) - len(decoder.getstate()[0])
    except UnicodeDecodeError:
        return result
    if b'\x00' in data:
        return result
    if stat.st_size <= MAX_BYTES and offset == 0 and len(data) <= MAX_BYTES:
        result.update(kind='text', editable=True, content=content, version=hashlib.sha256(data).hexdigest())
    else:
        end = offset + consumed
        result.update(kind='large-text', content=content, next_offset=end if end < stat.st_size else None)
    return result


def allowed(name: str) -> bool:
    name = name.lower()
    return name not in SKIP and not (name.startswith('.forge-') or name == '.env' or name.startswith('.env.') or
        name in {'id_rsa', 'id_ed25519'} or name.endswith(('.pem', '.key', '.p12', '.pfx')))


def root_path(value: str) -> Path:
    try:
        raw = Path(value).expanduser()
        if raw.is_symlink() or (hasattr(raw, 'is_junction') and raw.is_junction()):
            raise ValueError('Linked folders are not supported')
        candidate = raw
        if not candidate.is_absolute():
            from app.sandbox import PROJECT_ROOT
            candidate = PROJECT_ROOT / candidate
        candidate = candidate.resolve(strict=True)
        if not candidate.is_dir():
            raise ValueError('Not a directory')
        return candidate
    except (ValueError, OSError) as exc:
        raise SafeAPIError(400, 'workspace_invalid', 'Choose an existing, accessible project folder.') from exc


def target_path(root: Path, value: str) -> Path:
    parts = value.split('/')
    if (not value or any(p in {'', '.', '..'} or not allowed(p) or p.endswith((' ', '.'))
                        or (os.name == 'nt' and os.path.isreserved(p)) for p in parts)
            or any(ord(c) < 32 or c in '\\:' for c in value)):
        raise SafeAPIError(400, 'path_invalid', 'Use a relative project path such as src/main.py.')
    target = root.joinpath(*parts)
    for parent in [target, *target.parents]:
        if parent == root:
            break
        if parent.is_symlink() or (hasattr(parent, 'is_junction') and parent.is_junction()):
            raise SafeAPIError(400, 'path_invalid', 'Linked files and folders are not supported.')
    if not target.resolve().is_relative_to(root):
        raise SafeAPIError(400, 'path_invalid', 'Path must stay inside the selected project.')
    return target


def inventory(root: Path) -> dict:
    entries = []
    started = time.monotonic()
    pending = [root]
    truncated = False
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as children:
                for child in children:
                    if len(entries) >= 5000 or time.monotonic() - started > 2:
                        truncated = True
                        pending.clear()
                        break
                    if not allowed(child.name) or child.is_symlink():
                        continue
                    path = Path(child.path)
                    if hasattr(path, 'is_junction') and path.is_junction():
                        continue
                    directory = child.is_dir(follow_symlinks=False)
                    stat = child.stat(follow_symlinks=False)
                    entries.append({'path': path.relative_to(root).as_posix(),
                                    'kind': 'directory' if directory else 'file',
                                    'version': f'{stat.st_mtime_ns}:{stat.st_size}'})
                    if directory:
                        pending.append(path)
        except OSError:
            truncated = True
    return {'entries': sorted(entries, key=lambda row: row['path']), 'truncated': truncated}


def directory_page(root: Path, path: str = '', after: str = '', limit: int = 200) -> dict:
    folder = target_path(root, path) if path else root
    cursor = (after.casefold(), after)
    def candidates(children):
        for child in children:
            if not allowed(child.name) or (child.name.casefold(), child.name) <= cursor:
                continue
            try:
                candidate = Path(child.path)
                if child.is_symlink() or candidate.is_junction():
                    continue
                stat = child.stat(follow_symlinks=False)
                yield {'path': candidate.relative_to(root).as_posix(), 'name': child.name,
                       'kind': 'directory' if child.is_dir(follow_symlinks=False) else 'file',
                       'version': f'{stat.st_mtime_ns}:{stat.st_size}'}
            except OSError:
                continue
    try:
        with os.scandir(folder) as children:
            rows = heapq.nsmallest(limit + 1, candidates(children), key=lambda row: (row['name'].casefold(), row['name']))
    except OSError as exc:
        raise SafeAPIError(404, 'folder_unavailable', 'This folder is missing or inaccessible.') from exc
    return {'entries': rows[:limit], 'next_cursor': rows[limit - 1]['name'] if len(rows) > limit else None}


def read_file(root: Path, path: str) -> dict:
    target = target_path(root, path)
    if not target.is_file():
        raise SafeAPIError(404, 'file_missing', 'File no longer exists.')
    with target.open('rb') as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or b'\x00' in data:
        raise SafeAPIError(413, 'preview_unavailable', 'File is binary or exceeds 250 KB.')
    try:
        content = data.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise SafeAPIError(415, 'preview_unavailable', 'File is not UTF-8 text.') from exc
    return {'path': path, 'content': content, 'version': hashlib.sha256(data).hexdigest()}


def file_mentions(message: str) -> list[str]:
    """Extract likely relative filenames from a chat message."""
    return list(dict.fromkeys(re.findall(r"(?<![\w])(?:[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]{1,12}(?![\w])", message)))


def find_mentioned_file(root: Path, message: str) -> tuple[str, dict] | None:
    """Resolve one explicit filename; never guess when several files match."""
    mentions = file_mentions(message)
    if not mentions:
        return None
    entries = inventory(root)['entries']
    files = [row['path'] for row in entries if row['kind'] == 'file']
    for mention in mentions:
        normalized = mention.replace('\\', '/').strip('./')
        exact = [path for path in files if path.casefold() == normalized.casefold()]
        matches = exact or [path for path in files if Path(path).name.casefold() == Path(normalized).name.casefold()]
        if len(matches) > 1:
            raise SafeAPIError(409, 'ambiguous_file', f'Multiple project files match "{mention}". Include the folder path.')
        if matches:
            return matches[0], read_file(root, matches[0])
    return None
