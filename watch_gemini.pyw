"""轻量后台守护脚本：检测到 Gemini Windows 桌面端运行时自动拉起额度悬浮仪，关闭时随之退出。"""

import subprocess
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VENV_PYW = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
APP_PY = BASE_DIR / "app.py"

CHECK_INTERVAL = 5  # 每 5 秒检测一次进程列表
CREATE_NO_WINDOW = 0x08000000


def is_gemini_running() -> bool:
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq Gemini.exe", "/NH"],
            creationflags=CREATE_NO_WINDOW,
            text=True,
            errors="ignore",
        )
        return "gemini.exe" in out.lower()
    except Exception:
        return False


def main():
    hud_proc = None
    while True:
        running = is_gemini_running()
        if running:
            if hud_proc is None or hud_proc.poll() is not None:
                if VENV_PYW.exists() and APP_PY.exists():
                    hud_proc = subprocess.Popen(
                        [str(VENV_PYW), str(APP_PY)],
                        cwd=str(BASE_DIR),
                        creationflags=CREATE_NO_WINDOW,
                    )
        else:
            if hud_proc is not None and hud_proc.poll() is None:
                try:
                    hud_proc.terminate()
                except Exception:
                    pass
                hud_proc = None
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
