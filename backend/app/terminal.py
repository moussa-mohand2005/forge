"""Interactive Windows terminal transport, independent of the Uvicorn event loop."""
import asyncio
import logging
import os
import shutil
from contextlib import suppress
from pathlib import Path

from fastapi import WebSocket, WebSocketDisconnect

log = logging.getLogger(__name__)


def dimensions(message: dict) -> tuple[int, int]:
    def bounded(value, fallback, low, high):
        return max(low, min(high, value)) if type(value) is int else fallback
    return bounded(message.get('rows'), 24, 2, 200), bounded(message.get('cols'), 80, 10, 500)


async def serve_terminal(websocket: WebSocket, root: Path):
    await websocket.accept()
    process = None
    tasks = []
    try:
        if os.name != 'nt':
            raise RuntimeError('This terminal currently requires Windows.')
        try:
            from winpty import PtyProcess
        except ImportError as exc:
            raise RuntimeError('Install the backend requirements to enable the Windows terminal.') from exc
        start = await asyncio.wait_for(websocket.receive_json(), timeout=15)
        if not isinstance(start, dict) or start.get('type') != 'start':
            await websocket.close(code=1008, reason='Expected terminal start message')
            return
        shell = shutil.which('pwsh') or shutil.which('powershell') or 'powershell.exe'
        env = dict(os.environ, TERM='xterm-256color', COLORTERM='truecolor', PYWINPTY_BACKEND='0')
        process = await asyncio.to_thread(
            PtyProcess.spawn, [shell, '-NoLogo', '-NoProfile'],
            cwd=str(root), env=env, dimensions=dimensions(start), backend=0,
        )
        await websocket.send_json({'type': 'ready', 'shell': Path(shell).stem})
        acknowledged = asyncio.Event()

        async def relay():
            while True:
                try:
                    data = await asyncio.to_thread(process.read, 16384)
                except EOFError:
                    await websocket.send_json({'type': 'exit', 'code': process.exitstatus})
                    return
                if not data:
                    continue
                # Bound output queued in the browser when commands print rapidly.
                acknowledged.clear()
                await websocket.send_json({'type': 'output', 'data': data})
                await asyncio.wait_for(acknowledged.wait(), timeout=60)

        async def receive():
            while True:
                try:
                    message = await websocket.receive_json()
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                kind = message.get('type')
                if kind == 'input':
                    data = message.get('data')
                    if isinstance(data, str) and 0 < len(data) <= 65536:
                        await asyncio.to_thread(process.write, data)
                elif kind == 'resize':
                    await asyncio.to_thread(process.setwinsize, *dimensions(message))
                elif kind == 'ack':
                    acknowledged.set()
                elif kind == 'stop':
                    await websocket.send_json({'type': 'exit'})
                    return

        tasks = [asyncio.create_task(relay()), asyncio.create_task(receive())]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except (WebSocketDisconnect, EOFError, ConnectionError):
        pass
    except Exception as exc:
        log.exception('Terminal session failed')
        with suppress(Exception):
            await websocket.send_json({'type': 'error', 'data': str(exc) if isinstance(exc, RuntimeError) else 'Terminal unavailable. Restart this terminal or check the backend log.'})
    finally:
        for task in tasks:
            task.cancel()
        if process is not None:
            with suppress(Exception):
                await asyncio.to_thread(process.close, force=True)
        for task in tasks:
            with suppress(asyncio.CancelledError, Exception):
                await task
        with suppress(Exception):
            await websocket.close()
