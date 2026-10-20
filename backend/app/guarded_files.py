"""Create/remove one generated file while pinning its directory identity."""
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path


@contextmanager
def _windows_pins(parent):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    info = kernel.GetFileInformationByHandleEx
    info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    close = kernel.CloseHandle; close.argtypes = [wintypes.HANDLE]
    class Attributes(ctypes.Structure):
        _fields_ = [('attributes', wintypes.DWORD), ('tag', wintypes.DWORD)]
    with ExitStack() as stack:
        # No FILE_SHARE_WRITE/DELETE: directories cannot be retargeted or moved
        # between the validation and exclusive creation/cleanup operations.
        for directory in [*reversed(parent.parents), parent]:
            handle = create(str(directory), 0x80000000, 1, None, 3, 0x02000000 | 0x00200000, None)
            if handle == wintypes.HANDLE(-1).value:
                raise ValueError('Generated-test directory could not be pinned safely')
            stack.callback(close, handle)
            attributes = Attributes()
            if not info(handle, 9, ctypes.byref(attributes), ctypes.sizeof(attributes)):
                raise ValueError('Generated-test directory identity could not be verified')
            if attributes.attributes & 0x400:
                raise ValueError('Generated-test directory links are not supported')
        yield


@contextmanager
def generated_file(workspace: Path, parent: Path, name: str, code: str):
    """Owned exclusive file, never follow a linked directory at creation time."""
    if not parent.is_relative_to(workspace):
        raise ValueError('Generated test must remain inside the selected workspace')
    path = parent / name
    if os.name == 'nt':
        with _windows_pins(parent):
            with path.open('x', encoding='utf-8') as stream: stream.write(code)
            try: yield path
            finally: path.unlink(missing_ok=True)
    else:
        with ExitStack() as stack:
            directory = os.open(workspace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, directory)
            for part in parent.relative_to(workspace).parts:
                directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                stack.callback(os.close, directory)
            descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=directory)
            with os.fdopen(descriptor, 'w', encoding='utf-8') as stream: stream.write(code)
            try: yield path
            finally:
                try: os.unlink(name, dir_fd=directory)
                except FileNotFoundError: pass
