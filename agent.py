"""Win32 overlay and SYSTEM session launcher for UU privacy screensavers."""

import ctypes
import ctypes.wintypes as wt
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from dataclasses import asdict, dataclass

from playback import Playback, image_rect
from storage import APP_ID, CONFIG_LIMIT, SHARED_DIR, clean_config, monitor_settings, read_bitmap, read_json, write_json

TEST_WINDOW_CLASS = "UUPrivacyScreensaverTestWindow"
PRIVACY_WINDOW_CLASSES = (
    "GameViewerPrivateWindowClass",
    "GameViewerPrivacyMonitorWindowClass",
)
PRIVACY_WINDOW_TITLES = (
    "GameViewerPrivateWindowName",
    "GameViewerPrivacyMonitorWindowName",
)
GUARD_DIR = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "UU自定义屏保"
RUNTIME_DIR = GUARD_DIR / "runtime"


user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

log = logging.getLogger(APP_ID)


def setup_logging(prefix: str, directory: Path) -> None:
    log.setLevel(logging.INFO)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            directory / f"{prefix}.log", maxBytes=512 * 1024, backupCount=2, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)
    except Exception:  # noqa: BLE001
        pass
    stream = logging.StreamHandler()
    stream.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    log.addHandler(stream)


# ---------------------------------------------------------------- 结构体
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wt.BOOL, wt.HANDLE, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM
)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HANDLE),
        ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HANDLE),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


class MONITORINFOEX(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
        ("szDevice", wt.WCHAR * 32),
    ]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("lpReserved", wt.LPWSTR),
        ("lpDesktop", wt.LPWSTR),
        ("lpTitle", wt.LPWSTR),
        ("dwX", wt.DWORD),
        ("dwY", wt.DWORD),
        ("dwXSize", wt.DWORD),
        ("dwYSize", wt.DWORD),
        ("dwXCountChars", wt.DWORD),
        ("dwYCountChars", wt.DWORD),
        ("dwFillAttribute", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("wShowWindow", wt.WORD),
        ("cbReserved2", wt.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wt.HANDLE),
        ("hStdOutput", wt.HANDLE),
        ("hStdError", wt.HANDLE),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wt.HANDLE),
        ("hThread", wt.HANDLE),
        ("dwProcessId", wt.DWORD),
        ("dwThreadId", wt.DWORD),
    ]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", ctypes.c_long)]


class LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", LUID), ("Attributes", wt.DWORD)]


class TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wt.DWORD), ("Privileges", LUID_AND_ATTRIBUTES * 8)]


# ---------------------------------------------------------------- API 声明
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.SetWindowPos.restype = wt.BOOL
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
user32.SetWindowDisplayAffinity.restype = wt.BOOL
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wt.HWND, wt.HANDLE, wt.HANDLE, ctypes.c_void_p,
]
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wt.ATOM
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.UpdateLayeredWindow.argtypes = [
    wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
    wt.HDC, ctypes.POINTER(wt.POINT), wt.COLORREF,
    ctypes.c_void_p, wt.DWORD,
]
user32.UpdateLayeredWindow.restype = wt.BOOL
user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.c_void_p, MONITORENUMPROC, wt.LPARAM]
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFOEX)]
user32.GetMonitorInfoW.restype = wt.BOOL
user32.GetWindowDisplayAffinity.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.IsWindow.argtypes = [wt.HWND]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.DestroyWindow.argtypes = [wt.HWND]
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext.restype = wt.BOOL

gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wt.HANDLE
gdi32.SelectObject.argtypes = [wt.HDC, wt.HANDLE]
gdi32.SelectObject.restype = wt.HANDLE
gdi32.DeleteObject.argtypes = [wt.HANDLE]
gdi32.DeleteDC.argtypes = [wt.HDC]
gdi32.PatBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.SetStretchBltMode.argtypes = [wt.HDC, ctypes.c_int]
gdi32.SetBrushOrgEx.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wt.POINT)]
gdi32.StretchDIBits.argtypes = [
    wt.HDC, *([ctypes.c_int] * 8), ctypes.c_void_p,
    ctypes.POINTER(BITMAPINFO), wt.UINT, wt.DWORD,
]

advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
advapi32.DuplicateTokenEx.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wt.HANDLE)]
advapi32.SetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
advapi32.AdjustTokenPrivileges.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(TOKEN_PRIVILEGES), wt.DWORD, ctypes.c_void_p, ctypes.c_void_p]
advapi32.LookupPrivilegeValueW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.POINTER(LUID)]
advapi32.CreateProcessAsUserW.argtypes = [
    wt.HANDLE, wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL,
    wt.DWORD, ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION),
]
advapi32.CreateProcessAsUserW.restype = wt.BOOL
kernel32.GetModuleHandleW.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.WaitForSingleObject.restype = wt.DWORD
kernel32.WTSGetActiveConsoleSessionId.restype = wt.DWORD

kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.GetProcessTimes.argtypes = [wt.HANDLE, *([ctypes.POINTER(wt.FILETIME)] * 4)]
kernel32.ProcessIdToSessionId.argtypes = [wt.DWORD, ctypes.POINTER(wt.DWORD)]
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
kernel32.CreateMutexW.restype = wt.HANDLE

# ---------------------------------------------------------------- 常量
HWND_TOPMOST = wt.HWND(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_NOZORDER = 0x0004
SW_SHOWNOACTIVATE = 4
WDA_EXCLUDEFROMCAPTURE = 0x11
WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
ULW_OPAQUE = 0x4
HALFTONE = 4
SRCCOPY = 0x00CC0020
BLACKNESS = 0x00000042
DIB_RGB_COLORS = 0
TOKEN_QUERY = 0x8
TOKEN_ADJUST_PRIVILEGES = 0x20
TOKEN_DUPLICATE = 0x2
TOKEN_ASSIGN_PRIMARY = 0x1
TOKEN_ADJUST_SESSIONID = 0x100
MAXIMUM_ALLOWED = 0x02000000
SECURITY_IMPERSONATION = 2
TOKEN_PRIMARY = 1
TOKEN_SESSION_ID = 12
SE_PRIVILEGE_ENABLED = 0x2
WAIT_TIMEOUT = 0x102
CREATE_UNICODE_ENVIRONMENT = 0x400

WM_NCHITTEST = 0x0084
WM_MOUSEACTIVATE = 0x0021
HTTRANSPARENT = -1
MA_NOACTIVATE = 3

_wndproc_ref = None


def _overlay_wndproc(hwnd, msg, wparam, lparam):
    """让覆盖层完全不参与鼠标/键盘交互，事件穿透到下层。"""
    if msg == WM_NCHITTEST:
        return HTTRANSPARENT
    if msg == WM_MOUSEACTIVATE:
        return MA_NOACTIVATE
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def window_class_name(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


@dataclass(frozen=True)
class PrivacyWindow:
    hwnd: int
    pid: int
    thread: int
    created: int
    executable: str


def process_details(pid):
    process = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return None
    try:
        filename = ctypes.create_unicode_buffer(32768)
        length = wt.DWORD(len(filename))
        times = [wt.FILETIME() for _ in range(4)]
        if not kernel32.QueryFullProcessImageNameW(process, 0, filename, ctypes.byref(length)):
            return None
        if not kernel32.GetProcessTimes(process, *(ctypes.byref(value) for value in times)):
            return None
        creation = times[0]
        return filename.value, (creation.dwHighDateTime << 32) | creation.dwLowDateTime
    finally:
        kernel32.CloseHandle(process)


def window_identity(hwnd):
    pid = wt.DWORD()
    thread = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    details = process_details(pid.value) if thread else None
    if details is None:
        return None
    filename, created = details
    return PrivacyWindow(hwnd, pid.value, thread, created, filename)


def trusted_uu_executable(filename):
    path = Path(filename)
    if path.name.lower() not in {"gameviewerserver.exe", "gameviewer.exe"}:
        return False
    program_roots = ["ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"]
    return any(path.is_relative_to(Path(os.environ[name])) for name in program_roots if name in os.environ)


def find_privacy_windows(test_mode):
    found = []
    unverified = False

    def capture(hwnd, _lparam):
        nonlocal unverified
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            if test_mode:
                matches = window_class_name(hwnd) == TEST_WINDOW_CLASS
            else:
                matches = (window_class_name(hwnd) in PRIVACY_WINDOW_CLASSES
                           or window_title(hwnd) in PRIVACY_WINDOW_TITLES)
            if matches:
                identity = window_identity(hwnd)
                if identity and (test_mode or trusted_uu_executable(identity.executable)):
                    found.append(identity)
                else:
                    unverified = True
        except Exception:
            log.exception("识别隐私窗口失败")
        return True

    if not user32.EnumWindows(WNDENUMPROC(capture), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return sorted(found, key=lambda window: window.hwnd), unverified


def window_rect(hwnd):
    rect = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise ctypes.WinError(ctypes.get_last_error())
    return rect.left, rect.top, rect.right, rect.bottom


def move_window(hwnd, x, y):
    if not user32.SetWindowPos(hwnd, None, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER):
        raise ctypes.WinError(ctypes.get_last_error())
    if window_rect(hwnd)[:2] != (x, y):
        raise RuntimeError("UU 窗口未移动到预期位置")


@dataclass(frozen=True)
class Monitor:
    name: str
    rect: tuple[int, int, int, int]


def get_monitors():
    monitors = []
    failed = False

    def capture(hmon, _hdc, _rect, _lp):
        nonlocal failed
        info = MONITORINFOEX()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            rect = info.rcMonitor
            monitors.append(Monitor(info.szDevice, (rect.left, rect.top, rect.right, rect.bottom)))
        else:
            failed = True
        return True

    if not user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(capture), 0) or failed:
        raise RuntimeError("无法读取所有显示器")
    return sorted(monitors, key=lambda monitor: monitor.name)


class OverlayWindow:
    def __init__(self, rect):
        self.rect = rect
        left, top, right, bottom = rect
        self.hwnd = user32.CreateWindowExW(
            WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT,
            "UUPrivacyOverlayWindow", "", WS_POPUP, left, top, right - left, bottom - top,
            None, None, kernel32.GetModuleHandleW(None), None,
        )
        if not self.hwnd:
            raise RuntimeError("创建覆盖窗口失败")

    def prepare(self, bitmap, fit, shift=False):
        if sys.getwindowsversion().build < 19041:
            raise RuntimeError("系统版本不支持捕获排除（需要 Windows 10 2004 或更新版本）")
        if not user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE):
            raise RuntimeError("设置捕获排除失败")
        self.draw(bitmap, fit, shift)

    def draw(self, bitmap, fit, shift=False, offset=(0, 0)):
        left, top, right, bottom = self.rect
        width, height = right - left, bottom - top
        src_w, src_h, pixels = bitmap
        screen_dc = user32.GetDC(None)
        if not screen_dc:
            raise RuntimeError("无法获取屏幕绘图上下文")
        memory_dc = surface = previous = None
        try:
            memory_dc = gdi32.CreateCompatibleDC(screen_dc)
            surface = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
            if not memory_dc or not surface:
                raise RuntimeError("无法分配覆盖图像")
            previous = gdi32.SelectObject(memory_dc, surface)
            if not previous or previous == ctypes.c_void_p(-1).value:
                previous = None
                raise RuntimeError("无法选中覆盖图像")
            if not gdi32.PatBlt(memory_dc, 0, 0, width, height, BLACKNESS):
                raise RuntimeError("无法填充覆盖窗口")
            gdi32.SetStretchBltMode(memory_dc, HALFTONE)
            gdi32.SetBrushOrgEx(memory_dc, 0, 0, None)
            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            info.bmiHeader.biWidth = src_w
            info.bmiHeader.biHeight = -src_h
            info.bmiHeader.biPlanes = 1
            info.bmiHeader.biBitCount = 32
            x, y, draw_w, draw_h = image_rect(src_w, src_h, width, height, fit, shift, offset)
            drawn = gdi32.StretchDIBits(
                memory_dc, x, y, draw_w, draw_h, 0, 0, src_w, src_h,
                ctypes.c_char_p(pixels), ctypes.byref(info), DIB_RGB_COLORS, SRCCOPY,
            )
            if drawn in (0, -1):
                raise RuntimeError("缩放覆盖图片失败")
            size = wt.SIZE(width, height)
            source, destination = wt.POINT(0, 0), wt.POINT(left, top)
            if not user32.UpdateLayeredWindow(
                self.hwnd, screen_dc, ctypes.byref(destination), ctypes.byref(size),
                memory_dc, ctypes.byref(source), 0, None, ULW_OPAQUE,
            ):
                raise RuntimeError("更新覆盖窗口失败")
        finally:
            if previous:
                gdi32.SelectObject(memory_dc, previous)
            if surface:
                gdi32.DeleteObject(surface)
            if memory_dc:
                gdi32.DeleteDC(memory_dc)
            user32.ReleaseDC(None, screen_dc)

    def show(self):
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        if not self.keep_top():
            raise RuntimeError("无法显示覆盖窗口")

    def keep_top(self):
        affinity = wt.DWORD()
        return (user32.IsWindowVisible(self.hwnd)
                and user32.GetWindowDisplayAffinity(self.hwnd, ctypes.byref(affinity))
                and affinity.value == WDA_EXCLUDEFROMCAPTURE
                and user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                       SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE))

    def destroy(self):
        user32.DestroyWindow(self.hwnd)


def register_overlay_class() -> None:
    global _wndproc_ref
    _wndproc_ref = WNDPROC(_overlay_wndproc)
    wc = WNDCLASSW()
    wc.lpfnWndProc = _wndproc_ref
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.lpszClassName = "UUPrivacyOverlayWindow"
    if not user32.RegisterClassW(ctypes.byref(wc)):
        err = ctypes.get_last_error()
        if err not in (1410,):  # class already exists
            log.warning("注册窗口类失败 err=%s", err)


class Agent:
    def __init__(self, data_dir, runtime_dir, session, test_mode=False):
        self.data_dir = data_dir
        self.test_mode = test_mode
        self.session = session
        self.stop_path = runtime_dir / "stop.request"
        self.status_path = runtime_dir / f"status-{session}.json"
        self.journal_path = runtime_dir / f"restore-{session}.json"
        self.overlays = []
        self.frame_keys = []
        self.play_started_ms = 0
        self.next_frame_ms = None
        self.current_key = None
        self.status_key = None
        self.last_report = 0.0
        self.parked = {}

    def recover(self):
        try:
            journal = read_json(self.journal_path)
        except FileNotFoundError:
            return True
        self.parked = {item["window"]["hwnd"]: item for item in journal["windows"]}
        return self.deactivate()

    def report(self, state, detail=""):
        key = (state, detail)
        now = time.monotonic()
        if key == self.status_key and now - self.last_report < 2:
            return
        if key != self.status_key:
            log.info("%s %s", state, detail)
        write_json(self.status_path, {"state": state, "detail": detail, "updated": time.time()})
        self.status_key, self.last_report = key, now

    def save_journal(self):
        if self.parked:
            write_json(self.journal_path, {"windows": list(self.parked.values())})
        else:
            self.journal_path.unlink(missing_ok=True)

    def destroy_overlays(self):
        for window, _ in self.overlays:
            window.destroy()
        self.overlays.clear()
        self.frame_keys.clear()
        self.next_frame_ms = None
        self.current_key = None

    def restore(self, hwnd):
        item = self.parked[hwnd]
        original = PrivacyWindow(**item["window"])
        if user32.IsWindow(hwnd):
            current = window_identity(hwnd)
            if current is None:
                raise RuntimeError("暂时无法确认待恢复的 UU 窗口")
            if current == original and window_rect(hwnd)[:2] == tuple(item["destination"]):
                move_window(hwnd, *item["original"])
        del self.parked[hwnd]
        self.save_journal()

    def deactivate(self):
        try:
            for hwnd in list(self.parked):
                self.restore(hwnd)
        except (OSError, RuntimeError) as exc:
            self.report("restoring", f"正在重试恢复 UU 窗口：{exc}")
            return False
        self.destroy_overlays()
        return True

    def fail(self, detail):
        self.next_frame_ms = None
        self.current_key = None
        if self.deactivate():
            self.report("error", detail)

    def park(self, window, monitors):
        hwnd = window.hwnd
        if window_identity(hwnd) != window or not user32.IsWindowVisible(hwnd):
            raise RuntimeError("UU 窗口已变化")
        rect = window_rect(hwnd)
        item = self.parked.get(hwnd)
        if item is None:
            left = min(m.rect[0] for m in monitors) - (rect[2] - rect[0]) - 256
            top = min(m.rect[1] for m in monitors) - (rect[3] - rect[1]) - 256
            item = {"window": asdict(window), "original": rect[:2], "destination": (left, top)}
            self.parked[hwnd] = item
            self.save_journal()
        if rect[:2] != tuple(item["destination"]):
            move_window(hwnd, *item["destination"])

    def prepare(self, layout):
        checked_frames = set()
        for _, playback in layout:
            for asset in playback.assets[1:]:
                if asset not in checked_frames:
                    read_bitmap(self.data_dir, asset)
                    checked_frames.add(asset)
        for monitor, playback in layout:
            overlay = OverlayWindow(monitor.rect)
            self.overlays.append((overlay, playback))
            asset = playback.assets[0]
            overlay.prepare(read_bitmap(self.data_dir, asset), playback.fit, playback.shift)
            self.frame_keys.append((asset, (0, 0)))
        for overlay, _ in self.overlays:
            overlay.show()
        self.play_started_ms = time.monotonic_ns() // 1_000_000
        self.animate(self.play_started_ms)

    def animate(self, now_ms):
        self.next_frame_ms = None
        for index, (overlay, playback) in enumerate(self.overlays):
            asset, offset, delay = playback.sample(now_ms - self.play_started_ms)
            if (asset, offset) != self.frame_keys[index]:
                overlay.draw(read_bitmap(self.data_dir, asset), playback.fit, playback.shift, offset)
                self.frame_keys[index] = asset, offset
            if delay is not None:
                deadline = now_ms + delay
                self.next_frame_ms = deadline if self.next_frame_ms is None else min(self.next_frame_ms, deadline)

    def tick(self):
        try:
            cfg = clean_config(read_json(self.data_dir / "config.json", limit=CONFIG_LIMIT))
        except FileNotFoundError:
            cfg = clean_config({})
        if not cfg["enabled"]:
            if self.deactivate():
                self.report("paused")
            return

        windows, unverified = find_privacy_windows(self.test_mode)
        if not windows:
            if unverified:
                self.fail("检测到同名窗口，但无法确认它属于受支持的 UU 进程")
            elif self.deactivate():
                self.report("waiting")
            return
        if unverified:
            self.fail("存在无法确认归属的隐私窗口")
            return

        monitors = get_monitors()
        if not monitors:
            self.fail("没有可用的显示器")
            return
        entries = ((monitor, monitor_settings(cfg, monitor.name)) for monitor in monitors)
        layout = tuple((monitor, Playback.from_settings(entry)) for monitor, entry in entries if entry["covered"])
        if not layout:
            if self.deactivate():
                self.report("paused", "没有选中要覆盖的显示器")
            return
        if any(not playback.assets for _, playback in layout):
            self.fail("仍有选中的显示器未配置可用图片")
            return

        key = (tuple(windows), layout)
        if key != self.current_key:
            if not self.deactivate():
                return
            self.prepare(layout)
            self.current_key = key
        elif not all(overlay.keep_top() for overlay, _ in self.overlays):
            self.fail("覆盖窗口失效或捕获排除已关闭")
            return
        for window in windows:
            self.park(window, monitors)
        self.report("active", f"已覆盖 {len(layout)} / {len(monitors)} 块屏幕")

    def should_stop(self):
        return self.stop_path.exists() or (
            not self.test_mode and kernel32.WTSGetActiveConsoleSessionId() != self.session
        )

    def run(self):
        while not self.recover():
            pump_messages()
            time.sleep(0.3)
        try:
            next_check_ms = 0
            while True:
                now_ms = time.monotonic_ns() // 1_000_000
                try:
                    if now_ms >= next_check_ms:
                        if self.should_stop():
                            break
                        self.tick()
                        next_check_ms = now_ms + 300
                    if self.next_frame_ms is not None and now_ms >= self.next_frame_ms:
                        self.animate(now_ms)
                except (OSError, RuntimeError, ValueError) as exc:
                    self.fail(str(exc))
                    next_check_ms = now_ms + 300
                pump_messages()
                deadline = min(next_check_ms, self.next_frame_ms or next_check_ms)
                remaining = deadline - time.monotonic_ns() // 1_000_000
                if remaining > 0:
                    time.sleep(remaining / 1000)
        finally:
            while not self.deactivate():
                pump_messages()
                time.sleep(0.3)
            self.report("stopped")


# ---------------------------------------------------------------- SYSTEM 启动器
def enable_privileges(names: list[str]) -> None:
    token = wt.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(),
        TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
        ctypes.byref(token),
    ):
        log.warning("OpenProcessToken 失败 err=%s", ctypes.get_last_error())
        return
    tp = TOKEN_PRIVILEGES()
    tp.PrivilegeCount = 0
    for name in names:
        luid = LUID()
        if advapi32.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
            tp.Privileges[tp.PrivilegeCount].Luid = luid
            tp.Privileges[tp.PrivilegeCount].Attributes = SE_PRIVILEGE_ENABLED
            tp.PrivilegeCount += 1
    if tp.PrivilegeCount:
        advapi32.AdjustTokenPrivileges(token, False, ctypes.byref(tp), 0, None, None)
    kernel32.CloseHandle(token)


def spawn_agent_in_session(session: int) -> PROCESS_INFORMATION | None:
    token = wt.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(),
        TOKEN_DUPLICATE | TOKEN_ASSIGN_PRIMARY | TOKEN_QUERY | TOKEN_ADJUST_PRIVILEGES | TOKEN_ADJUST_SESSIONID,
        ctypes.byref(token),
    ):
        log.error("OpenProcessToken 失败 err=%s", ctypes.get_last_error())
        return None
    dup = wt.HANDLE()
    if not advapi32.DuplicateTokenEx(
        token, MAXIMUM_ALLOWED, None, SECURITY_IMPERSONATION, TOKEN_PRIMARY, ctypes.byref(dup)
    ):
        log.error("DuplicateTokenEx 失败 err=%s", ctypes.get_last_error())
        kernel32.CloseHandle(token)
        return None
    sid = wt.DWORD(session)
    if not advapi32.SetTokenInformation(dup, TOKEN_SESSION_ID, ctypes.byref(sid), ctypes.sizeof(sid)):
        log.error("SetTokenInformation 失败 err=%s", ctypes.get_last_error())
        kernel32.CloseHandle(token)
        kernel32.CloseHandle(dup)
        return None

    exe = sys.executable
    cmdline = ctypes.create_unicode_buffer(f'"{exe}" --agent')
    log.info("准备投放代理 exe=%s exists=%s", exe, os.path.exists(exe))
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(STARTUPINFOW)
    si.lpDesktop = "winsta0\\default"
    pi = PROCESS_INFORMATION()
    ok = advapi32.CreateProcessAsUserW(
        dup, None, cmdline, None, None, False,
        CREATE_UNICODE_ENVIRONMENT, None, None, ctypes.byref(si), ctypes.byref(pi),
    )
    err = ctypes.get_last_error()
    kernel32.CloseHandle(token)
    kernel32.CloseHandle(dup)
    if not ok:
        log.error("创建守护代理失败 err=%s", err)
        return None
    log.info("已在会话 %s 启动守护代理 pid=%s", session, pi.dwProcessId)
    return pi


def run_launcher() -> int:
    setup_logging("launcher", RUNTIME_DIR)
    enable_privileges(
        ["SeTcbPrivilege", "SeAssignPrimaryTokenPrivilege", "SeIncreaseQuotaPrivilege", "SeImpersonatePrivilege"]
    )
    proc = None
    stop_path = RUNTIME_DIR / "stop.request"
    try:
        while True:
            if proc is not None and kernel32.WaitForSingleObject(proc.hProcess, 0) != WAIT_TIMEOUT:
                kernel32.CloseHandle(proc.hProcess)
                kernel32.CloseHandle(proc.hThread)
                proc = None
            if proc is None:
                if stop_path.exists():
                    return 0
                session = kernel32.WTSGetActiveConsoleSessionId()
                if session != 0xFFFFFFFF:
                    proc = spawn_agent_in_session(session)
            time.sleep(1)
    finally:
        if proc is not None:
            kernel32.CloseHandle(proc.hProcess)
            kernel32.CloseHandle(proc.hThread)


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wt.HWND),
        ("message", wt.UINT),
        ("wParam", wt.WPARAM),
        ("lParam", wt.LPARAM),
        ("time", wt.DWORD),
        ("pt", wt.POINT),
    ]


user32.PeekMessageW.argtypes = [ctypes.POINTER(MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]


def pump_messages() -> None:
    msg = MSG()
    while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def current_session():
    session = wt.DWORD()
    if not kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)):
        raise ctypes.WinError(ctypes.get_last_error())
    return session.value


def run_agent(test_mode=False) -> int:
    test_dir = os.environ.get("UU_SCREENSAVER_DATA_DIR")
    if test_mode and not test_dir:
        raise SystemExit("测试模式需要设置独立的 UU_SCREENSAVER_DATA_DIR")
    data_dir = Path(test_dir).resolve() if test_mode else SHARED_DIR
    runtime_dir = data_dir / "runtime" if test_mode else RUNTIME_DIR
    setup_logging("agent", runtime_dir)
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    register_overlay_class()
    session = current_session()
    mutex = kernel32.CreateMutexW(None, False,
                                  f"Local\\{APP_ID}Agent{'Test' if test_mode else ''}")
    exists = ctypes.get_last_error() == 183
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not exists:
            Agent(data_dir, runtime_dir, session, test_mode).run()
    except KeyboardInterrupt:
        pass
    finally:
        kernel32.CloseHandle(mutex)
    return 0
