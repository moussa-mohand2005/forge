"""Bounded capture/lifecycle for one owned container CLI process."""
from dataclasses import dataclass
import subprocess
import threading
import time


@dataclass
class ProcessResult:
    status: str
    returncode: int | None
    stdout: str
    stderr: str
    output_limited: bool = False


def run_bounded(command, *, cwd, env, timeout, limit, cancel_event=None, cleanup=None):
    process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False)
    chunks = [bytearray(), bytearray()]
    lock = threading.Lock()
    overflow = threading.Event()
    def drain(pipe, index):
        try:
            while data := pipe.read1(4096):
                with lock:
                    remaining = max(0, limit - sum(map(len, chunks)))
                    chunks[index].extend(data[:remaining])
                    if len(data) > remaining: overflow.set()
        finally:
            pipe.close()
    readers = [threading.Thread(target=drain, args=(pipe, index), daemon=True)
               for index, pipe in enumerate((process.stdout, process.stderr))]
    for reader in readers: reader.start()
    deadline = time.monotonic() + timeout
    status = None
    try:
        while process.poll() is None:
            if cancel_event is not None and cancel_event.is_set(): status = 'cancelled'
            elif overflow.is_set(): status = 'failed'
            elif time.monotonic() >= deadline: status = 'timed_out'
            if status is not None: break
            time.sleep(0.025)
    finally:
        if status is not None:
            if cleanup is not None:
                try: cleanup()
                except Exception: pass
            if process.poll() is None: process.kill()
        process.wait()
        for reader in readers: reader.join(timeout=2)
        # A container created concurrently with the first rm must also be removed.
        if cleanup is not None:
            try: cleanup()
            except Exception: pass
    return ProcessResult(status or ('failed' if overflow.is_set() or process.returncode else 'completed'),
        process.returncode, *(bytes(value).decode('utf-8', errors='replace') for value in chunks),
        output_limited=overflow.is_set())
