import ctypes
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.request
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
THEMES_DIR = BASE_DIR / "themes"
LEGACY_HUD_HTML = BASE_DIR / "hud_ui.html"
PROFILE_DIR = BASE_DIR / "profile"
STATE_FILE = BASE_DIR / "state.json"
COOKIES_FILE = BASE_DIR / "cookies.json"
PID_FILE = BASE_DIR / "hud.pid"
ERROR_LOG = BASE_DIR / "hud_error.log"
PROFILE_DIR.mkdir(exist_ok=True)
THEMES_DIR.mkdir(exist_ok=True)

USAGE_URL = "https://gemini.google.com/usage"
AUTO_REFRESH_SECONDS = 120   # 2 分钟温和刷新（常态模式 / App 在前台时）
RESUME_REFRESH_COOLDOWN = 60 # 切回 Gemini App 时，若距上次同步 >= 60s 立即补刷

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/132.0.0.0 Safari/537.36 Edg/132.0.0.0"
)


def log_error(context: str, exc: Exception = None):
    try:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        detail = traceback.format_exc() if exc else ""
        with ERROR_LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {context}\n{detail}\n")
    except Exception:
        pass


_APP_MUTEX_HANDLE = None


def acquire_app_singleton_mutex() -> bool:
    """通过 Windows 命名互斥锁保证全局仅存在一个 HUD 实例；若已有存活实例则直接退让退出，杜绝互相杀进程导致闪烁。"""
    global _APP_MUTEX_HANDLE
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    handle = k32.CreateMutexW(None, False, "Local\\GeminiAppQuotaHUD_App_Mutex")
    err = ctypes.get_last_error()
    if not handle:
        return True
    if err == 183:  # ERROR_ALREADY_EXISTS
        k32.CloseHandle(handle)
        return False
    _APP_MUTEX_HANDLE = handle
    return True


def cleanup_previous_instance():
    """仅在显式 --restart 时结束残留的旧 HUD 进程，避免锁死 profile/ 目录。"""
    try:
        if PID_FILE.exists():
            old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
            if old_pid and old_pid != os.getpid():
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
                k32.OpenProcess.restype = wintypes.HANDLE
                k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
                k32.TerminateProcess.restype = wintypes.BOOL
                k32.CloseHandle.argtypes = [wintypes.HANDLE]
                k32.CloseHandle.restype = wintypes.BOOL
                PROCESS_TERMINATE = 0x0001
                handle = k32.OpenProcess(PROCESS_TERMINATE, False, old_pid)
                if handle:
                    k32.TerminateProcess(handle, 0)
                    k32.CloseHandle(handle)
                    time.sleep(0.45)
    except Exception:
        pass


try:
    import webview
except Exception as exc:
    log_error("import webview failed", exc)
    ctypes.windll.user32.MessageBoxW(
        0,
        f"Missing dependency pywebview:\n{exc}\n\nPlease re-run Start_Quota_HUD.bat.",
        "Gemini App Quota HUD",
        0x10,
    )
    raise


class MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


# Win32 / DWM 常量与 64 位安全签名
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT = 0x0000
WM_QUIT = 0x0012

WINEVENTPROC = ctypes.WINFUNCTYPE(
    None,
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.HWND,
    wintypes.LONG,
    wintypes.LONG,
    wintypes.DWORD,
    wintypes.DWORD,
)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindowAsync.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.SetWinEventHook.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HMODULE,
    WINEVENTPROC,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
]
user32.SetWinEventHook.restype = wintypes.HANDLE
user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
user32.UnhookWinEvent.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

dwmapi.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.POINTER(MARGINS)]
dwmapi.DwmExtendFrameIntoClientArea.restype = ctypes.c_long


def _get_process_basename(pid: int) -> str:
    if not pid:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wintypes.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name.lower()
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(handle)
    return ""


def _is_gemini_app_foreground(my_pid: int, hwnd: int = None) -> bool:
    fg = hwnd or user32.GetForegroundWindow()
    if not fg:
        return False
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    if pid.value == my_pid:
        return True

    proc_name = _get_process_basename(pid.value)
    if "gemini" in proc_name:
        return True

    title_buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(fg, title_buf, 256)
    title = title_buf.value.strip().lower()
    if title == "gemini" or title.startswith("gemini ") or title.startswith("gemini -") or title == "google gemini":
        if not any(b in title for b in ("google chrome", "microsoft edge", "firefox", "brave", "opera")):
            return True
    return False


def list_skins() -> list[Path]:
    skins = sorted(THEMES_DIR.glob("*.html"), key=lambda p: p.name.lower())
    # 确保 star-bloom.html 默认排在首位
    skins.sort(key=lambda p: (0 if p.name.lower() == "star-bloom.html" else 1, p.name.lower()))
    if not skins and LEGACY_HUD_HTML.exists():
        return [LEGACY_HUD_HTML]
    return skins


def load_state() -> dict:
    try:
        if STATE_FILE.exists():
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {"x": 48, "y": 36, "theme": "night", "skin": "star-bloom.html", "display_mode": "follow_app"}


def save_state(**kwargs):
    try:
        data = load_state()
        x = kwargs.get("x")
        y = kwargs.get("y")
        if x is not None and y is not None and x > -2000 and y > -2000:
            data["x"] = int(x)
            data["y"] = int(y)
        for key in ("theme", "skin", "display_mode"):
            val = kwargs.get(key)
            if val is not None:
                data[key] = val
        STATE_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def load_cookie_header() -> str:
    try:
        if COOKIES_FILE.exists():
            data = json.loads(COOKIES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data:
                return "; ".join(f"{k}={v}" for k, v in data.items() if v)
    except Exception:
        pass
    return ""


def save_cookies_from_webview(cookie_list) -> bool:
    try:
        jar = {}
        for item in cookie_list or []:
            if hasattr(item, "items"):
                for name, morsel in item.items():
                    val = morsel.value if hasattr(morsel, "value") else str(morsel)
                    if name and val:
                        jar[name] = val
        if jar:
            COOKIES_FILE.write_text(json.dumps(jar, ensure_ascii=False), encoding="utf-8")
            return True
    except Exception as exc:
        log_error("save_cookies_from_webview failed", exc)
    return False


def _format_iso_reset(iso_str: str, is_weekly: bool) -> str:
    if not iso_str:
        return ""
    try:
        cleaned = iso_str.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned).astimezone()
        if is_weekly:
            return f"{dt.month}月{dt.day}日 {dt.strftime('%H:%M')}"
        return dt.strftime("%H:%M")
    except Exception:
        return ""


def _extract_enclosing_object(text: str, pos: int, max_levels: int = 2, forbid: str = "") -> str | None:
    """从 pos 出发，逐层向外找包含 percentageUsed 且不含 forbid 的最小 JSON 对象 {...}，杜绝跨池串台。"""
    left_search = pos
    for _ in range(max_levels):
        depth = 0
        l_idx = -1
        for i in range(left_search - 1, -1, -1):
            ch = text[i]
            if ch == "}":
                depth += 1
            elif ch == "{":
                if depth == 0:
                    l_idx = i
                    break
                depth -= 1
        if l_idx == -1:
            return None

        depth = 0
        r_idx = -1
        for i in range(l_idx + 1, len(text)):
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                if depth == 0:
                    r_idx = i
                    break
                depth -= 1
        if r_idx == -1:
            return None

        obj = text[l_idx : r_idx + 1]
        if forbid and forbid in obj:
            return None
        if '"percentageUsed"' in obj:
            return obj
        left_search = l_idx
    return None


def _parse_relay_pool(html_text: str, pool_name: str, is_weekly: bool):
    """从 gemini.google.com/usage SSR 页面内嵌的 Relay JSON 中按对象边界精准提取配额与 ISO 重置时间。"""
    other_pool = "GXU_FIVE_HOURLY" if pool_name == "GXU_WEEKLY" else "GXU_WEEKLY"
    for m in re.finditer(re.escape(pool_name), html_text):
        idx = m.start()
        start = max(0, idx - 1200)
        end = min(len(html_text), idx + 1200)
        prefix = html_text[start:idx].replace('\\\\"', '"').replace('\\"', '"')
        unescaped = html_text[start:end].replace('\\\\"', '"').replace('\\"', '"')

        obj = _extract_enclosing_object(unescaped, len(prefix), max_levels=2, forbid=other_pool)
        if not obj:
            continue

        m_pct = re.search(r'"percentageUsed"\s*:\s*([0-9]+(?:\.[0-9]+)?)', obj)
        if not m_pct:
            continue
        raw_str = m_pct.group(1)
        raw_pct = float(raw_str)
        if raw_pct < 1.0 or (raw_pct == 1.0 and "." in raw_str):
            pct = round(raw_pct * 100)
        else:
            pct = round(raw_pct)
        pct = max(0, min(100, int(pct)))

        reset = ""
        m_ts = re.search(r'"windowRefreshesAt"\s*:\s*"([^"]+)"', obj)
        if m_ts:
            reset = _format_iso_reset(m_ts.group(1), is_weekly=is_weekly)
        return pct, reset
    return None, ""


def fetch_quota_via_http() -> dict | None:
    """纯 Python 轻量直连拉取（0 额外浏览器内存，~200ms 完成）。失败时返回 None 交由临时兜底路径处理。"""
    cookie_header = load_cookie_header()
    if not cookie_header:
        return None
    try:
        req = urllib.request.Request(
            USAGE_URL,
            headers={
                "User-Agent": USER_AGENT,
                "Cookie": cookie_header,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            final_url = resp.geturl() or ""
            if "accounts.google.com" in final_url or "ServiceLogin" in final_url:
                return {"need_login": True}
            html = resp.read().decode("utf-8", errors="ignore")

        s_pct, s_reset = _parse_relay_pool(html, "GXU_FIVE_HOURLY", is_weekly=False)
        w_pct, w_reset = _parse_relay_pool(html, "GXU_WEEKLY", is_weekly=True)
        if s_pct is not None or w_pct is not None:
            return {
                "found": True,
                "short_pct": s_pct,
                "short_reset": s_reset,
                "weekly_pct": w_pct,
                "weekly_reset": w_reset,
            }
    except Exception:
        return None
    return None


def _get_form(win):
    if not win:
        return None
    try:
        from webview.platforms.winforms import BrowserView
        return BrowserView.instances.get(win.uid)
    except Exception:
        return None


def _enable_dwm_alpha_and_hide_taskbar(win, hide_taskbar: bool = True):
    form = _get_form(win)
    if not form:
        return
    try:
        from System import Func, Type
        from System.Drawing import Color

        def _set_bg():
            try:
                form.BackColor = Color.Black
            except Exception:
                pass

        if form.InvokeRequired:
            form.Invoke(Func[Type](_set_bg))
        else:
            _set_bg()

        hwnd = int(form.Handle.ToInt64())
        if not hwnd:
            return

        margins = MARGINS(-1, -1, -1, -1)
        dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(margins))

        if hide_taskbar:
            ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            new_ex = (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            if new_ex != ex:
                user32.ShowWindow(hwnd, SW_HIDE)
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_ex)
                user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    except Exception as exc:
        log_error("_enable_dwm_alpha_and_hide_taskbar failed", exc)


JS_CHECK_LOGIN = r"""
(() => {
  const url = window.location.href || '';
  if (url.includes('accounts.google.com') || url.includes('ServiceLogin')) {
    return 'need_login';
  }
  const btns = Array.from(document.querySelectorAll('a, button'));
  for (const b of btns) {
    const t = (b.innerText || '').trim().toLowerCase();
    if (t === 'sign in' || t === '登录') return 'need_login';
  }
  return 'ok';
})()
"""

JS_SCRAPE_QUOTA = r"""
(() => {
  const url = window.location.href || '';
  if (url.includes('accounts.google.com') || url.includes('ServiceLogin')) {
    return { need_login: true };
  }

  const text = (document.body && document.body.innerText) ? document.body.innerText : '';
  const lines = text.split(/\r?\n/).map(s => s.trim()).filter(Boolean);

  const hasUsageSignals = lines.some(l =>
    /usage\s*limit|current\s*usage|weekly\s*limit|5[\s-]*hour|用量限制|当前用量|每周|周上限|5\s*小时|使用量上限/i.test(l)
  );
  if (!hasUsageSignals) {
    return { found: false };
  }

  let shortIdx = -1;
  let weeklyIdx = -1;
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (shortIdx === -1 && /current\s*usage|5[\s-]*hour|当前用量|5\s*小时|当前使用|現在の使用量/i.test(l) && l.length < 48) {
      shortIdx = i;
    } else if (weeklyIdx === -1 && /weekly|7[\s-]*day|每周|周上限|本周|1週間/i.test(l) && l.length < 48) {
      weeklyIdx = i;
    }
  }

  function parseBlock(blockLines, isWeekly) {
    let pct = null;
    let reset = '';
    const joined = blockLines.join(' | ');

    for (const l of blockLines) {
      const m = l.match(/(\d{1,3})\s*%/);
      if (m && pct === null) {
        const v = parseInt(m[1], 10);
        if (v >= 0 && v <= 100) pct = v;
      }
    }

    if (isWeekly) {
      const mCnDate = joined.match(/(\d{1,2}月\d{1,2}日(?:\s*\d{1,2}:\d{2})?)/);
      const mEnDate = joined.match(/((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,?\s*\d{1,2}:\d{2}\s*(?:AM|PM)?)?)/i);
      const mWkDay = joined.match(/((?:周[一二三四五六日天]|星期[一二三四五六日天]|Mon|Tue|Wed|Thu|Fri|Sat|Sun)[^|,\n]{0,14})/i);
      const mAfter = joined.match(/(?:resets?|refresh(?:es)?|重置|刷新|恢复)(?:时间|于|在|\s+at|\s+on)?[：:\s]*([^|，,\n]{3,24})/i);
      if (mCnDate) reset = mCnDate[1].trim();
      else if (mEnDate) reset = mEnDate[1].trim();
      else if (mWkDay) reset = mWkDay[1].trim();
      else if (mAfter) reset = mAfter[1].trim();
    } else {
      const mHm = joined.match(/(\d{1,2}:\d{2}\s*(?:AM|PM)?)/i);
      const mAfter = joined.match(/(?:resets?|refresh(?:es)?|重置|刷新|恢复)(?:时间|于|在|\s+at|\s+on)?[：:\s]*([^|，,\n]{2,16})/i);
      if (mHm) reset = mHm[1].trim();
      else if (mAfter) reset = mAfter[1].trim();
    }

    return { pct, reset: reset.slice(0, 20) };
  }

  let shortRes = { pct: null, reset: '' };
  let weeklyRes = { pct: null, reset: '' };

  if (shortIdx !== -1 && weeklyIdx !== -1) {
    if (shortIdx < weeklyIdx) {
      shortRes = parseBlock(lines.slice(shortIdx, weeklyIdx), false);
      weeklyRes = parseBlock(lines.slice(weeklyIdx, Math.min(lines.length, weeklyIdx + 8)), true);
    } else {
      weeklyRes = parseBlock(lines.slice(weeklyIdx, shortIdx), true);
      shortRes = parseBlock(lines.slice(shortIdx, Math.min(lines.length, shortIdx + 8)), false);
    }
  } else {
    const bars = Array.from(document.querySelectorAll('[role="progressbar"], progress'));
    const barVals = [];
    for (const b of bars) {
      const raw = b.getAttribute('aria-valuenow') || b.getAttribute('value');
      const maxRaw = b.getAttribute('aria-valuemax') || b.getAttribute('max') || '100';
      if (raw !== null && raw !== '') {
        const num = parseFloat(raw);
        const maxNum = parseFloat(maxRaw) || 100;
        if (!isNaN(num)) barVals.push(Math.round((num / maxNum) * 100));
      }
    }
    if (shortIdx !== -1) shortRes = parseBlock(lines.slice(shortIdx, shortIdx + 6), false);
    if (weeklyIdx !== -1) weeklyRes = parseBlock(lines.slice(weeklyIdx, weeklyIdx + 6), true);
    if (shortRes.pct === null && barVals.length >= 1) shortRes.pct = barVals[0];
    if (weeklyRes.pct === null && barVals.length >= 2) weeklyRes.pct = barVals[1];
  }

  if (shortRes.pct === null && weeklyRes.pct === null) {
    return { found: false };
  }

  return {
    found: true,
    short_pct: shortRes.pct,
    short_reset: shortRes.reset,
    weekly_pct: weeklyRes.pct,
    weekly_reset: weeklyRes.reset,
  };
})()
"""


class QuotaController:
    def __init__(self, state: dict):
        self.hud_win = None
        self.portal_win = None
        self.portal_visible = False
        self.is_quitting = False
        self.theme = state.get("theme", "night")
        self.skin_name = state.get("skin", "star-bloom.html")
        self.display_mode = state.get("display_mode", "follow_app")
        if self.display_mode not in ("follow_app", "always_on"):
            self.display_mode = "follow_app"

        self.portal_ready = threading.Event()
        self.stop_event = threading.Event()
        self.sync_lock = threading.Lock()
        self._save_timer = None
        self._chrome_ready = False

        self.hud_visible = True
        self.last_quota = None
        self.last_sync_ts = 0.0
        self._last_portal_fallback_ts = 0.0
        self._hook_thread_id = 0
        self._win_event_cb = None
        self._destroying_temp_portal = False
        self._skin_lock = threading.Lock()
        self._startup_grace_until = time.time() + 3.0

    def init_hud_chrome(self):
        hide = not self._chrome_ready
        _enable_dwm_alpha_and_hide_taskbar(self.hud_win, hide_taskbar=hide)
        self._chrome_ready = True

    def on_hud_loaded(self):
        def _after_load():
            self.init_hud_chrome()
            for delay in (0.12, 0.45):
                time.sleep(delay)
                if self.is_quitting:
                    return
                self.push_display_mode()
                if self.last_quota:
                    self.push_to_hud(self.last_quota)
        threading.Thread(target=_after_load, daemon=True).start()

    def set_theme(self, theme: str):
        if theme not in ("night", "day"):
            return
        self.theme = theme
        save_state(theme=theme)

    def request_initial_state(self):
        def _push():
            self.push_display_mode()
            if self.last_quota:
                self.push_to_hud(self.last_quota)
        threading.Thread(target=_push, daemon=True).start()

    def next_skin(self):
        if not self._skin_lock.acquire(blocking=False):
            return
        def _switch():
            try:
                skins = list_skins()
                if len(skins) <= 1 or not self.hud_win:
                    return
                names = [p.name for p in skins]
                try:
                    idx = names.index(self.skin_name)
                except ValueError:
                    idx = 0
                nxt = skins[(idx + 1) % len(skins)]
                self.skin_name = nxt.name
                save_state(skin=self.skin_name)
                self.hud_win.load_url(nxt.as_uri())
                time.sleep(0.35)
            except Exception as exc:
                log_error("next_skin failed", exc)
            finally:
                self._skin_lock.release()
        threading.Thread(target=_switch, daemon=True).start()

    def push_display_mode(self):
        if not self.hud_win or self.is_quitting:
            return
        try:
            self.hud_win.evaluate_js(
                f"window.setDisplayMode && window.setDisplayMode({json.dumps(self.display_mode)})"
            )
        except Exception:
            pass

    def toggle_display_mode(self):
        self.display_mode = "always_on" if self.display_mode == "follow_app" else "follow_app"
        save_state(display_mode=self.display_mode)
        self.push_display_mode()
        self._update_hud_visibility(force_check=True)

    def _set_hud_visible(self, visible: bool, ensure_topmost: bool = False):
        form = _get_form(self.hud_win)
        if not form:
            return
        try:
            hwnd = int(form.Handle.ToInt64())
            if not hwnd:
                return
            actually_visible = bool(user32.IsWindowVisible(hwnd))
            if visible:
                if not actually_visible or not self.hud_visible:
                    user32.ShowWindowAsync(hwnd, SW_SHOWNOACTIVATE)
                if not actually_visible or not self.hud_visible or ensure_topmost:
                    user32.SetWindowPos(
                        hwnd,
                        wintypes.HWND(HWND_TOPMOST),
                        0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
                self.hud_visible = True
            else:
                if actually_visible or self.hud_visible:
                    user32.ShowWindowAsync(hwnd, SW_HIDE)
                self.hud_visible = False
        except Exception:
            pass

    def _update_hud_visibility(self, fg_hwnd: int = None, force_check: bool = False):
        if self.is_quitting:
            return
        if not force_check and time.time() < self._startup_grace_until:
            return
        if self.display_mode == "always_on" or self.portal_visible:
            self._set_hud_visible(True, ensure_topmost=force_check)
            return

        should_show = _is_gemini_app_foreground(os.getpid(), fg_hwnd)
        was_hidden = not self.hud_visible
        self._set_hud_visible(should_show, ensure_topmost=should_show and (was_hidden or force_check))

        # 跟随 App 模式：切回 Gemini 且距上次同步超过冷却时间，立刻静默补刷一次
        if should_show and was_hidden and (time.time() - self.last_sync_ts >= RESUME_REFRESH_COOLDOWN):
            self.refresh_now()

    def start_foreground_event_hook(self):
        """使用 Win32 SetWinEventHook 事件驱动监听前台切换：闲置 0% CPU，切窗 0ms 响应。"""
        def _hook_thread():
            self._hook_thread_id = kernel32.GetCurrentThreadId()

            def _on_fg_change(h_hook, event, hwnd, id_obj, id_child, thread_id, event_time):
                self._update_hud_visibility(fg_hwnd=hwnd)

            self._win_event_cb = WINEVENTPROC(_on_fg_change)
            hook = user32.SetWinEventHook(
                EVENT_SYSTEM_FOREGROUND,
                EVENT_SYSTEM_FOREGROUND,
                0,
                self._win_event_cb,
                0,
                0,
                WINEVENT_OUTOFCONTEXT,
            )
            if not hook:
                log_error("SetWinEventHook failed")
                return

            # 启动缓冲结束后校准一次当前前台状态
            def _post_grace_check():
                if not self.stop_event.wait(3.1):
                    self._update_hud_visibility(force_check=True)
            threading.Thread(target=_post_grace_check, daemon=True).start()

            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), 0, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            user32.UnhookWinEvent(hook)

        threading.Thread(target=_hook_thread, daemon=True).start()

    def on_hud_moved(self, x: int, y: int):
        if self._save_timer:
            self._save_timer.cancel()
        self._save_timer = threading.Timer(0.4, save_state, kwargs={"x": x, "y": y})
        self._save_timer.daemon = True
        self._save_timer.start()

    def push_to_hud(self, payload: dict):
        if not self.hud_win or self.is_quitting:
            return
        self.last_quota = payload
        try:
            self.hud_win.evaluate_js(
                f"window.updateQuota && window.updateQuota({json.dumps(payload, ensure_ascii=False)})"
            )
        except Exception:
            pass

    def set_syncing(self, syncing: bool):
        if not self.hud_win or self.is_quitting:
            return
        try:
            flag = "true" if syncing else "false"
            self.hud_win.evaluate_js(f"window.setSyncing && window.setSyncing({flag})")
        except Exception:
            pass

    def set_window_size(self, width: int, height: int):
        if not self.hud_win or self.is_quitting:
            return
        w = max(48, min(720, int(width)))
        h = max(48, min(240, int(height)))

        def _do():
            try:
                self.hud_win.resize(w, h)
            except Exception:
                pass

        threading.Thread(target=_do, daemon=True).start()

    def _create_portal(self, show_now: bool):
        if self.portal_win is not None:
            return
        self.portal_ready.clear()
        win = webview.create_window(
            "Gemini 官方用量同步",
            url=USAGE_URL,
            width=1040,
            height=720,
            x=120 if show_now else -32000,
            y=80 if show_now else -32000,
            hidden=False,
        )

        def on_loaded():
            self.portal_ready.set()
            if not self.portal_visible and not self.is_quitting:
                try:
                    win.hide()
                except Exception:
                    pass

        def on_closing():
            # 绝不在 UI 线程的 on_closing 内调用 get_cookies()，否则会自锁死 WinForms 线程
            if self.is_quitting or self._destroying_temp_portal:
                return True
            self.portal_visible = False
            try:
                win.hide()
            except Exception:
                pass

            def _after_user_close():
                try:
                    save_cookies_from_webview(win.get_cookies())
                except Exception:
                    pass
                self._destroy_temp_portal()
                self._sync_once()
                self._update_hud_visibility(force_check=True)

            threading.Thread(target=_after_user_close, daemon=True).start()
            return False

        win.events.loaded += on_loaded
        win.events.closing += on_closing
        self.portal_win = win
        self.portal_visible = show_now

    def _destroy_temp_portal(self):
        """临时兜底抓完数据与 Cookie 后立即销毁隐藏浏览器，释放 ~150MB 内存。"""
        win = self.portal_win
        if win and not self.portal_visible:
            self.portal_win = None
            self.portal_ready.clear()
            self._destroying_temp_portal = True
            try:
                win.destroy()
            except Exception:
                pass
            finally:
                self._destroying_temp_portal = False

    def show_portal(self):
        def _do():
            self.portal_visible = True
            self._set_hud_visible(True)
            if self.portal_win is None:
                self._create_portal(show_now=True)
            else:
                try:
                    self.portal_win.move(120, 80)
                    self.portal_win.show()
                except Exception:
                    pass
        threading.Thread(target=_do, daemon=True).start()

    def toggle_portal(self):
        def _do():
            if self.portal_win is None:
                self.show_portal()
                return
            if self.portal_visible:
                try:
                    save_cookies_from_webview(self.portal_win.get_cookies())
                except Exception:
                    pass
                self.portal_visible = False
                self._destroy_temp_portal()
                self._update_hud_visibility(force_check=True)
            else:
                self.show_portal()
        threading.Thread(target=_do, daemon=True).start()

    def quit_app(self):
        self.is_quitting = True
        self.stop_event.set()
        if self._hook_thread_id:
            try:
                user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        try:
            if self.hud_win:
                save_state(
                    x=self.hud_win.x,
                    y=self.hud_win.y,
                    theme=self.theme,
                    skin=self.skin_name,
                    display_mode=self.display_mode,
                )
        except Exception:
            pass
        try:
            if PID_FILE.exists():
                PID_FILE.unlink()
        except Exception:
            pass

        def _close():
            try:
                if self.portal_win:
                    self.portal_win.destroy()
            except Exception:
                pass
            try:
                if self.hud_win:
                    self.hud_win.destroy()
            except Exception:
                pass
            time.sleep(2.0)
            os._exit(0)
        threading.Thread(target=_close, daemon=True).start()

    def refresh_now(self):
        threading.Thread(target=self._sync_once, daemon=True).start()

    def _safe_eval(self, js: str):
        if not self.portal_win or not self.portal_ready.is_set() or self.is_quitting:
            return None
        try:
            return self.portal_win.evaluate_js(js)
        except Exception:
            return None

    def _sync_via_temp_portal(self) -> dict | None:
        """临时拉起隐藏 WebView2 提取最新 Cookie 与额度，完成后立刻销毁释放内存。"""
        if self.portal_win is None:
            self._create_portal(show_now=False)
        if not self.portal_ready.wait(timeout=18):
            self._destroy_temp_portal()
            return None

        result = None
        for _ in range(10):
            if self.is_quitting:
                return None
            if self._safe_eval(JS_CHECK_LOGIN) == "need_login":
                self._destroy_temp_portal()
                return {"need_login": True}

            result = self._safe_eval(JS_SCRAPE_QUOTA)
            if result and result.get("found"):
                break
            time.sleep(0.8)

        # 保存最新 Cookie 供后续纯 HTTP 直连使用
        if self.portal_win:
            try:
                save_cookies_from_webview(self.portal_win.get_cookies())
            except Exception:
                pass

        self._destroy_temp_portal()
        return result

    def _sync_once(self):
        if not self.sync_lock.acquire(blocking=False):
            return
        self.set_syncing(True)
        try:
            # 1) 优先走零内存占用的纯 HTTP 直连
            result = fetch_quota_via_http()

            # 2) 若直连失败、未命中格式，或静态 cookies.json 因 Google 会话轮换返回 need_login，
            #    走一次临时隐藏 WebView2（带 5 分钟冷却）自动用持久化 profile 续期 Cookie 并抓取
            if not result or not result.get("found"):
                now = time.time()
                if now - self._last_portal_fallback_ts >= 300:
                    self._last_portal_fallback_ts = now
                    portal_res = self._sync_via_temp_portal()
                    if portal_res:
                        result = portal_res

            if result and result.get("need_login"):
                self.push_to_hud({"need_login": True})
            elif result and result.get("found"):
                result["updated_at"] = datetime.now().strftime("%H:%M")
                self.last_sync_ts = time.time()
                self.push_to_hud(result)
        except Exception as exc:
            log_error("_sync_once failed", exc)
        finally:
            self.set_syncing(False)
            self.sync_lock.release()

    def background_loop(self):
        time.sleep(0.35)
        self.init_hud_chrome()
        self.push_display_mode()
        self.start_foreground_event_hook()
        time.sleep(0.6)
        self._sync_once()

        # 每 3 秒做一次轻量可见性/置顶自愈（兜底 WinEventHook 漏事件或失去置顶），满 120 秒自动同步一次
        while not self.stop_event.wait(3.0):
            self._update_hud_visibility(force_check=True)
            if self.display_mode == "follow_app" and not self.hud_visible:
                continue
            if time.time() - self.last_sync_ts >= AUTO_REFRESH_SECONDS:
                self._sync_once()


class JsApi:
    def __init__(self, ctrl: QuotaController):
        self._ctrl = ctrl

    def set_window_size(self, width: int, height: int):
        self._ctrl.set_window_size(width, height)
        return True

    def set_theme(self, theme: str):
        self._ctrl.set_theme(theme)
        return True

    def request_initial_state(self):
        self._ctrl.request_initial_state()
        return True

    def next_skin(self):
        self._ctrl.next_skin()
        return True

    def toggle_display_mode(self):
        self._ctrl.toggle_display_mode()
        return True

    def refresh_now(self):
        self._ctrl.refresh_now()
        return True

    def toggle_portal(self):
        self._ctrl.toggle_portal()
        return True

    def show_portal(self):
        self._ctrl.show_portal()
        return True

    def quit_app(self):
        self._ctrl.quit_app()
        return True


def main():
    force_restart = "--restart" in sys.argv[1:]
    if force_restart:
        cleanup_previous_instance()
        # 等待旧进程句柄释放
        acquired = False
        for _ in range(10):
            if acquire_app_singleton_mutex():
                acquired = True
                break
            time.sleep(0.15)
        if not acquired:
            sys.exit(0)
    else:
        if not acquire_app_singleton_mutex():
            sys.exit(0)

    try:
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass

    state = load_state()
    ctrl = QuotaController(state)
    api = JsApi(ctrl)

    skins = list_skins()
    skin_map = {p.name: p for p in skins}
    active_skin = skin_map.get(ctrl.skin_name) or skins[0]
    ctrl.skin_name = active_skin.name

    hud_win = webview.create_window(
        "Gemini App Quota HUD",
        url=active_skin.as_uri(),
        width=66,
        height=66,
        min_size=(48, 48),
        x=int(state.get("x", 48)),
        y=int(state.get("y", 36)),
        resizable=False,
        frameless=True,
        transparent=True,
        shadow=False,
        on_top=True,
        easy_drag=False,
        js_api=api,
    )
    hud_win.events.moved += ctrl.on_hud_moved
    hud_win.events.loaded += lambda: ctrl.on_hud_loaded()
    ctrl.hud_win = hud_win

    webview.start(
        func=ctrl.background_loop,
        gui="edgechromium",
        private_mode=False,
        storage_path=str(PROFILE_DIR),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log_error("main crashed", exc)
        raise
