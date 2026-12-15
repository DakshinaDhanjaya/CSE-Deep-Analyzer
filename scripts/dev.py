import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from server.app import find_free_port


def _wait_for_health(url: str, timeout_sec: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.25)
    return False


def _stop_proc(proc: subprocess.Popen[bytes] | subprocess.Popen[str] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(
            ['taskkill', '/F', '/T', '/PID', str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        proc.terminate()


def main() -> int:
    port = find_free_port('127.0.0.1')
    env = os.environ.copy()
    env['CSE_API_PORT'] = str(port)
    env['VITE_API_ORIGIN'] = f'http://127.0.0.1:{port}'
    if os.path.isdir(r'C:\Program Files\nodejs') and r'C:\Program Files\nodejs' not in env.get('PATH', ''):
        env['PATH'] = r'C:\Program Files\nodejs;' + env.get('PATH', '')

    api_proc = subprocess.Popen(
        [sys.executable, '-m', 'server.main'],
        cwd=str(ROOT_DIR),
        env=env,
    )
    vite_proc = None
    try:
        if not _wait_for_health(f'http://127.0.0.1:{port}/api/health'):
            print('Python API failed to become healthy', file=sys.stderr)
            return 1

        if '--api-only' in sys.argv:
            return api_proc.wait()

        npx_cmd = shutil.which('npx.cmd', path=env.get('PATH')) or shutil.which('npx', path=env.get('PATH')) or 'npx.cmd'
        vite_proc = subprocess.Popen(
            [npx_cmd, 'vite', '--host', '127.0.0.1', '--port', '3000'],
            cwd=str(ROOT_DIR),
            env=env,
        )
        return vite_proc.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        _stop_proc(vite_proc)
        _stop_proc(api_proc)


if __name__ == '__main__':
    raise SystemExit(main())
