"""Exercise real bounded child processes, without needing a Docker daemon."""
import sys
import threading
import time

from app.container_process import run_bounded


def test_child_output_cannot_grow_beyond_the_capture_limit(tmp_path):
    result = run_bounded([sys.executable, '-c', "import sys; sys.stdout.write('x'*2000000)"],
        cwd=tmp_path, env=None, timeout=5, limit=1000)
    assert result.status == 'failed' and result.output_limited
    assert len(result.stdout) + len(result.stderr) <= 1000


def test_cancelled_child_is_stopped_and_cleanup_called(tmp_path):
    cancelled = threading.Event(); calls = []
    timer = threading.Timer(0.2, cancelled.set); timer.start()
    started = time.monotonic()
    result = run_bounded([sys.executable, '-c', 'import time; time.sleep(30)'],
        cwd=tmp_path, env=None, timeout=10, limit=1000,
        cancel_event=cancelled, cleanup=lambda: calls.append('cleaned'))
    timer.join()
    assert result.status == 'cancelled' and calls
    assert time.monotonic() - started < 5


def test_timeout_stops_child_and_cleans_up(tmp_path):
    calls = []
    result = run_bounded([sys.executable, '-c', 'import time; time.sleep(30)'],
        cwd=tmp_path, env=None, timeout=0.2, limit=1000, cleanup=lambda: calls.append('cleaned'))
    assert result.status == 'timed_out' and calls


def test_cli_disconnect_still_reconciles_owned_container(tmp_path):
    calls=[]
    result=run_bounded([sys.executable,'-c','raise SystemExit(17)'],cwd=tmp_path,env=None,
        timeout=5,limit=1000,cleanup=lambda:calls.append('removed'))
    assert result.status=='failed' and calls
