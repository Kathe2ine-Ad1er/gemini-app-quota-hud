"""轻量后台守护脚本：检测到 Gemini Windows 桌面端运行时自动拉起额度悬浮仪，关闭时随之退出。"""

import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VENV_PYW = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
APP_PY = BASE_DIR / "app.py"
PID_FILE = BASE_DIR / "hud.pid"

CHECK_INTERVAL = 5  # 每 5 秒检测一次进程列表
CREATE_NO_WINDOW = 0x08000000
ERROR_ALREADY_EXISTS = 183
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def acquire_single_instance_mutex():
    """通过 Windows 命名互斥锁（use_last_error=True）严格保证全局只有一个守护进程。"""
    handle = kernel32.CreateMutexW(None, False, "Local\\GeminiAppQuotaHUD_Watcher_Mutex")
    err = ctypes.get_last_error()
    if not handle or err == ERROR_ALREADY_EXISTS:
        if handle:
            kernel32.CloseHandle(handle)
        return None
    return handle


def is_pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = wintypes.DWORD(0)
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return code.value == STILL_ACTIVE
        return False
    finally:
        kernel32.CloseHandle(handle)


def is_hud_running() -> bool:
    """检查 hud.pid 对应的悬浮仪进程是否仍在运行（无论由守护脚本还是手动双击启动）。"""
    try:
        if PID_FILE.exists():
            pid = int(PID_FILE.read_text(encoding="utf-8").strip())
            if is_pid_alive(pid):
                return True
    except Exception:
        pass
    return False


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
    mutex_handle = acquire_single_instance_mutex()
    if not mutex_handle:
        sys.exit(0)

    hud_proc = None
    try:
        while True:
            running = is_gemini_running()
            if running:
                # 仅当当前确实没有存活的 HUD 进程时才拉起，避免与手动启动或已有实例冲突
                if (hud_proc is None or hud_proc.poll() is not None) and not is_hud_running():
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
    finally:
        kernel32.CloseHandle(mutex_handle)


if __name__ == "__main__":
    main()
