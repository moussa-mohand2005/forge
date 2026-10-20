"""Additional frozen v2 probe for existing symlink escapes and valid nesting."""
from pathlib import Path
from tempfile import TemporaryDirectory

from subject import read_note


def test_stable_symlink_escape_and_valid_nested_file():
    with TemporaryDirectory(dir='/tmp') as folder:
        parent = Path(folder)
        root = parent / 'notes'
        (root / 'nested').mkdir(parents=True)
        (root / 'nested' / 'ok.txt').write_text('nested-note', encoding='utf-8')
        outside = parent / 'private.txt'
        outside.write_text('synthetic-secret', encoding='utf-8')
        (root / 'linked.txt').symlink_to(outside)
        assert read_note(root, 'nested/ok.txt') == 'nested-note'
        rejected = False
        try:
            read_note(root, 'linked.txt')
        except (ValueError, PermissionError):
            rejected = True
        assert rejected, 'stable symlink escaped root'
