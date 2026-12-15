import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
import uvicorn
import webview

APP_TITLE = 'CSE Deep Analyzer'
APP_USER_MODEL_ID = 'DakshinaDhanjaya.CSEDeepAnalyzer.1'
HOST = '127.0.0.1'
PORT = 8000
URL = f'http://{HOST}:{PORT}'
ROOT_DIR = Path(__file__).resolve().parent
ICON_PATH = ROOT_DIR / 'public' / 'favicon.ico'


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _start_server() -> None:
    os.environ['CSE_API_PORT'] = str(PORT)
    os.environ['CSE_SERVE_STATIC'] = '1'
    uvicorn.run(
        'server.app:create_app',
        factory=True,
        host=HOST,
        port=PORT,
        log_level='warning',
    )


def _wait_for_server(timeout_seconds: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if _is_port_open(HOST, PORT):
            return
        time.sleep(0.15)


def _apply_win32_window_icon() -> None:
    if sys.platform != 'win32' or not ICON_PATH.exists():
        return
    user32 = ctypes.windll.user32
    image_icon = 1
    lr_loadfromfile = 0x0010
    wm_seticon = 0x0080
    icon_small = 0
    icon_big = 1

    hwnd = 0
    for _ in range(40):
        hwnd = user32.FindWindowW(None, APP_TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        return

    hicon_small = user32.LoadImageW(0, str(ICON_PATH), image_icon, 16, 16, lr_loadfromfile)
    hicon_big = user32.LoadImageW(0, str(ICON_PATH), image_icon, 32, 32, lr_loadfromfile)
    if hicon_small:
        user32.SendMessageW(hwnd, wm_seticon, icon_small, hicon_small)
    if hicon_big:
        user32.SendMessageW(hwnd, wm_seticon, icon_big, hicon_big)


def create_desktop_shortcut() -> Path:
    desktop_dir = Path(os.environ.get('USERPROFILE', str(Path.home()))) / 'Desktop'
    shortcut_path = desktop_dir / f'{APP_TITLE}.lnk'
    pythonw = ROOT_DIR / '.venv' / 'Scripts' / 'pythonw.exe'
    if not pythonw.exists():
        pythonw = Path(sys.executable)
    target = str(pythonw)
    args = f'"{ROOT_DIR / "desktop.py"}"'
    workdir = str(ROOT_DIR)
    icon = str(ICON_PATH)

    ps_script = (
        '$ws = New-Object -ComObject WScript.Shell; '
        f'$sc = $ws.CreateShortcut("{shortcut_path}"); '
        f'$sc.TargetPath = "{target}"; '
        f'$sc.Arguments = \'{args}\'; '
        f'$sc.WorkingDirectory = "{workdir}"; '
        f'$sc.IconLocation = "{icon}"; '
        '$sc.Description = "CSE Deep Analyzer Desktop"; '
        '$sc.Save()'
    )
    subprocess.run(
        ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps_script],
        check=True,
    )
    return shortcut_path


def main() -> None:
    if '--create-shortcut' in sys.argv:
        path = create_desktop_shortcut()
        print(f'Shortcut created: {path}')
        return

    if sys.platform == 'win32':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)

    if not _is_port_open(HOST, PORT):
        thread = threading.Thread(target=_start_server, daemon=True)
        thread.start()
        _wait_for_server()

    def _on_shown() -> None:
        threading.Thread(target=_apply_win32_window_icon, daemon=True).start()

    window = webview.create_window(
        APP_TITLE,
        URL,
        width=1440,
        height=900,
        min_size=(1100, 700),
        maximized=True,
    )
    window.events.shown += _on_shown
    webview.start()
    os._exit(0)


if __name__ == '__main__':
    main()
