"""Win32 overlay and SYSTEM session launcher for UU privacy screensavers."""

import ctypes
import ctypes.wintypes as wt
import logging
import os
import re
import sys
import time
import winreg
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
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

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


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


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


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [
        ("hdc", wt.HDC), ("erase", wt.BOOL), ("rect", wt.RECT),
        ("restore", wt.BOOL), ("update", wt.BOOL), ("reserved", wt.BYTE * 32),
    ]


user32.SetLayeredWindowAttributes.argtypes = [wt.HWND, wt.COLORREF, wt.BYTE, wt.DWORD]
user32.BeginPaint.argtypes = [wt.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.BeginPaint.restype = wt.HDC
user32.EndPaint.argtypes = [wt.HWND, ctypes.POINTER(PAINTSTRUCT)]
user32.RedrawWindow.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT), wt.HANDLE, wt.UINT]
gdi32.BitBlt.argtypes = [wt.HDC, *([ctypes.c_int] * 4), wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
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
advapi32.OpenProcessToken.restype = wt.BOOL
advapi32.DuplicateTokenEx.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wt.HANDLE)]
advapi32.DuplicateTokenEx.restype = wt.BOOL
advapi32.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
advapi32.GetTokenInformation.restype = wt.BOOL
advapi32.SetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
advapi32.SetTokenInformation.restype = wt.BOOL
advapi32.AdjustTokenPrivileges.argtypes = [wt.HANDLE, wt.BOOL, ctypes.POINTER(TOKEN_PRIVILEGES), wt.DWORD, ctypes.c_void_p, ctypes.c_void_p]
advapi32.AdjustTokenPrivileges.restype = wt.BOOL
advapi32.LookupPrivilegeValueW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, ctypes.POINTER(LUID)]
advapi32.LookupPrivilegeValueW.restype = wt.BOOL
advapi32.CreateProcessAsUserW.argtypes = [
    wt.HANDLE, wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL,
    wt.DWORD, ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION),
]
advapi32.CreateProcessAsUserW.restype = wt.BOOL
dwmapi.DwmSetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.GetModuleHandleW.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CloseHandle.restype = wt.BOOL
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.WaitForSingleObject.restype = wt.DWORD
kernel32.WTSGetActiveConsoleSessionId.restype = wt.DWORD

kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
kernel32.GetProcessTimes.argtypes = [wt.HANDLE, *([ctypes.POINTER(wt.FILETIME)] * 4)]
kernel32.GetProcessTimes.restype = wt.BOOL
kernel32.ProcessIdToSessionId.argtypes = [wt.DWORD, ctypes.POINTER(wt.DWORD)]
kernel32.ProcessIdToSessionId.restype = wt.BOOL
kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wt.BOOL
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wt.BOOL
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
DWMWA_EXCLUDED_FROM_PEEK = 12
WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
LWA_ALPHA = 2
RDW_INVALIDATE = 1
RDW_UPDATENOW = 0x100
WM_PAINT = 0x0F
_paint_windows = {}
HALFTONE = 4
SRCCOPY = 0x00CC0020
BLACKNESS = 0x00000042
DIB_RGB_COLORS = 0
TOKEN_QUERY = 0x8
TOKEN_ADJUST_PRIVILEGES = 0x20
TOKEN_DUPLICATE = 0x2
TOKEN_ASSIGN_PRIMARY = 0x1
TOKEN_ADJUST_DEFAULT = 0x80
TOKEN_ADJUST_SESSIONID = 0x100
TOKEN_ALL_ACCESS = 0x000F01FF
MAXIMUM_ALLOWED = 0x02000000
SECURITY_IMPERSONATION = 2
TOKEN_PRIMARY = 1
TOKEN_SESSION_ID = 12
TOKEN_UIACCESS = 26
ERROR_NOT_ALL_ASSIGNED = 1300
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
SE_PRIVILEGE_ENABLED = 0x2
WAIT_TIMEOUT = 0x102
CREATE_UNICODE_ENVIRONMENT = 0x400

WM_NCHITTEST = 0x0084
WM_MOUSEACTIVATE = 0x0021
HTTRANSPARENT = -1
MA_NOACTIVATE = 3
EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_OBJECT_SHOW = 0x8002
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
WINHOOKPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)

_wndproc_ref = None
_win_hooks = []
_win_event_seq = 0


def _overlay_wndproc(hwnd, msg, wparam, lparam):
    """让覆盖层完全不参与鼠标/键盘交互，事件穿透到下层。"""
    if msg == WM_PAINT and hwnd in _paint_windows:
        overlay = _paint_windows[hwnd]
        paint = PAINTSTRUCT()
        dc = user32.BeginPaint(hwnd, ctypes.byref(paint))
        try:
            overlay.painted = bool(dc and gdi32.BitBlt(
                dc, 0, 0, overlay.width, overlay.height, overlay.memory_dc, 0, 0, SRCCOPY,
            ))
            if dc and not overlay.painted:
                gdi32.PatBlt(dc, 0, 0, overlay.width, overlay.height, BLACKNESS)
        finally:
            user32.EndPaint(hwnd, ctypes.byref(paint))
        return 0
    if msg == WM_NCHITTEST:
        return HTTRANSPARENT
    if msg == WM_MOUSEACTIVATE:
        return MA_NOACTIVATE
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _window_event_hook(_hook, _event, _hwnd, id_object, id_child, _thread, _time):
    """别的窗口被置顶/显示时记一次事件，覆盖层据此立刻重新置顶。

    仅靠 300ms 的定时重新置顶挡不住“鼠标悬停任务栏图标弹出的缩略图”：
    这类窗口在显示瞬间就会盖住覆盖层，必须抢在它之后的下一轮立刻重抬。
    """
    global _win_event_seq
    if id_object == 0 and id_child == 0:
        _win_event_seq += 1


def install_window_hooks() -> None:
    if _win_hooks:
        return
    user32.SetWinEventHook.argtypes = [wt.DWORD, wt.DWORD, wt.HMODULE, WINHOOKPROC, wt.DWORD, wt.DWORD, wt.DWORD]
    user32.SetWinEventHook.restype = wt.HANDLE
    proc = WINHOOKPROC(_window_event_hook)
    for low, high in ((EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND), (EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW)):
        hook = user32.SetWinEventHook(low, high, None, proc, 0, 0, WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        if hook:
            _win_hooks.append((hook, proc))
        else:
            log.warning("安装窗口事件钩子失败 err=%s", ctypes.get_last_error())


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


_signature_cache: dict[tuple[str, int, int], bool] = {}


def _extract_exe_path(command: str) -> Path | None:
    text = (command or "").strip()
    if not text:
        return None
    if text.startswith('"'):
        end = text.find('"', 1)
        if end == -1:
            return None
        candidate = text[1:end]
    else:
        match = re.match(r"^(.*?\.exe)(?:\s|,|$)", text, flags=re.IGNORECASE)
        candidate = match.group(1) if match else text.split(",", 1)[0].strip()
    return Path(candidate) if candidate else None


def _registry_uu_roots(include_hkcu: bool = False) -> list[Path]:
    roots: list[Path] = []
    seen: set[str] = set()

    def add_dir(path: Path | None) -> None:
        if not path:
            return
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        key = str(resolved).casefold()
        if key not in seen:
            seen.add(key)
            roots.append(resolved)

    def read_value(hive, subkey: str, name: str) -> str:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                value, _ = winreg.QueryValueEx(key, name)
                return str(value) if value else ""
        except OSError:
            return ""

    image_path = read_value(
        winreg.HKEY_LOCAL_MACHINE,
        r"SYSTEM\CurrentControlSet\Services\GameViewerService",
        "ImagePath",
    )
    svc_exe = _extract_exe_path(image_path)
    if svc_exe and svc_exe.name.lower() == "gameviewerservice.exe":
        add_dir(svc_exe.parent)

    hives = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\GameViewer"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\GameViewer"),
    ]
    if include_hkcu:
        hives.append((winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\GameViewer"))
    for hive, subkey in hives:
        install_dir = read_value(hive, subkey, "InstallLocation").strip().strip('"')
        if install_dir:
            add_dir(Path(install_dir))
        for field in ("DisplayIcon", "UninstallString"):
            exe = _extract_exe_path(read_value(hive, subkey, field))
            if exe:
                add_dir(exe.parent)
    return roots


def uu_install_roots(include_hkcu: bool = False) -> list[Path]:
    """返回已知的 UU 远程安装目录（默认目录 + 注册表服务/卸载项）。"""
    roots: list[Path] = []
    seen: set[str] = set()
    for name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        base = os.environ.get(name)
        if base:
            candidate = Path(base) / "Netease" / "GameViewer"
            key = str(candidate).casefold()
            if key not in seen:
                seen.add(key)
                roots.append(candidate)
    for root in _registry_uu_roots(include_hkcu=include_hkcu):
        key = str(root).casefold()
        if key not in seen:
            seen.add(key)
            roots.append(root)
    return roots


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", wt.BYTE * 8),
    ]


class _WINTRUST_FILE_INFO(ctypes.Structure):
    _fields_ = [
        ("cbStruct", wt.DWORD),
        ("pcwszFilePath", wt.LPCWSTR),
        ("hFile", wt.HANDLE),
        ("pgKnownSubject", ctypes.c_void_p),
    ]


class _WINTRUST_DATA(ctypes.Structure):
    _fields_ = [
        ("cbStruct", wt.DWORD),
        ("pPolicyCallbackData", ctypes.c_void_p),
        ("pSIPClientData", ctypes.c_void_p),
        ("dwUIChoice", wt.DWORD),
        ("fdwRevocationChecks", wt.DWORD),
        ("dwUnionChoice", wt.DWORD),
        ("pFile", ctypes.POINTER(_WINTRUST_FILE_INFO)),
        ("dwStateAction", wt.DWORD),
        ("hWVTStateData", wt.HANDLE),
        ("pwszURLReference", wt.LPCWSTR),
        ("dwProvFlags", wt.DWORD),
        ("dwUIContext", wt.DWORD),
        ("pSignatureSettings", ctypes.c_void_p),
    ]


class _CRYPTOAPI_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.c_void_p)]


class _CRYPT_ALGORITHM_IDENTIFIER(ctypes.Structure):
    _fields_ = [("pszObjId", ctypes.c_void_p), ("Parameters", _CRYPTOAPI_BLOB)]


class _CERT_INFO(ctypes.Structure):
    _fields_ = [
        ("dwVersion", wt.DWORD),
        ("SerialNumber", _CRYPTOAPI_BLOB),
        ("SignatureAlgorithm", _CRYPT_ALGORITHM_IDENTIFIER),
        ("Issuer", _CRYPTOAPI_BLOB),
        ("NotBefore", wt.FILETIME),
        ("NotAfter", wt.FILETIME),
        ("Subject", _CRYPTOAPI_BLOB),
    ]


def _is_netease_signer(subject: str) -> bool:
    norm = (subject or "").strip().rstrip(".").casefold()
    return (
        norm == "netease (hangzhou) network co., ltd"
        or norm == "netease, inc"
        or ("netease" in norm and "hangzhou" in norm and "network" in norm)
    )


def verify_netease_signature(path: Path) -> bool:
    """离线校验文件 Authenticode 签名是否有效且由网易签署（带 mtime/size 缓存）。"""
    try:
        st = path.stat()
    except OSError:
        return False
    cache_key = (str(path).casefold(), st.st_mtime_ns, st.st_size)
    if cache_key in _signature_cache:
        return _signature_cache[cache_key]
    result = False
    try:
        wintrust = ctypes.WinDLL("wintrust", use_last_error=True)
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        file_info = _WINTRUST_FILE_INFO()
        file_info.cbStruct = ctypes.sizeof(_WINTRUST_FILE_INFO)
        file_info.pcwszFilePath = str(path)
        trust = _WINTRUST_DATA()
        trust.cbStruct = ctypes.sizeof(_WINTRUST_DATA)
        trust.dwUIChoice = 2          # WTD_UI_NONE
        trust.fdwRevocationChecks = 0  # WTD_REVOKE_NONE
        trust.dwUnionChoice = 1       # WTD_CHOICE_FILE
        trust.pFile = ctypes.pointer(file_info)
        trust.dwStateAction = 1       # WTD_STATEACTION_VERIFY
        trust.dwProvFlags = 0x1000    # WTD_CACHE_ONLY_URL_RETRIEVAL
        action = _GUID(0x00AAC56B, 0xCD44, 0x11D0, (wt.BYTE * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))
        wintrust.WinVerifyTrust.argtypes = [wt.HWND, ctypes.POINTER(_GUID), ctypes.POINTER(_WINTRUST_DATA)]
        wintrust.WinVerifyTrust.restype = ctypes.c_long
        status = wintrust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(trust))
        trust.dwStateAction = 2  # WTD_STATEACTION_CLOSE
        wintrust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(trust))
        if status == 0:
            crypt32.CryptQueryObject.argtypes = [
                wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.DWORD,
                ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD),
                ctypes.POINTER(wt.HANDLE), ctypes.POINTER(wt.HANDLE), ctypes.c_void_p,
            ]
            crypt32.CryptQueryObject.restype = wt.BOOL
            crypt32.CryptMsgGetParam.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, ctypes.c_void_p, ctypes.POINTER(wt.DWORD)]
            crypt32.CryptMsgGetParam.restype = wt.BOOL
            crypt32.CertFindCertificateInStore.argtypes = [
                wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_void_p, ctypes.c_void_p,
            ]
            crypt32.CertFindCertificateInStore.restype = ctypes.c_void_p
            crypt32.CertGetNameStringW.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
            crypt32.CertGetNameStringW.restype = wt.DWORD
            crypt32.CertFreeCertificateContext.argtypes = [ctypes.c_void_p]
            crypt32.CertCloseStore.argtypes = [wt.HANDLE, wt.DWORD]
            crypt32.CryptMsgClose.argtypes = [wt.HANDLE]

            store = wt.HANDLE()
            msg = wt.HANDLE()
            if crypt32.CryptQueryObject(
                1, ctypes.c_wchar_p(str(path)), 0x400, 2, 0,
                None, None, None, ctypes.byref(store), ctypes.byref(msg), None,
            ):
                try:
                    needed = wt.DWORD()
                    if crypt32.CryptMsgGetParam(msg, 6, 0, None, ctypes.byref(needed)) and needed.value:
                        buf = ctypes.create_string_buffer(needed.value)
                        if crypt32.CryptMsgGetParam(msg, 6, 0, buf, ctypes.byref(needed)):
                            # CMSG_SIGNER_INFO starts with dwVersion(4), Issuer(BLOB), SerialNumber(BLOB)
                            offset = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4
                            info = _CERT_INFO()
                            issuer_off = offset
                            serial_off = issuer_off + ctypes.sizeof(_CRYPTOAPI_BLOB)
                            info.Issuer = _CRYPTOAPI_BLOB.from_buffer_copy(buf.raw[issuer_off:issuer_off + ctypes.sizeof(_CRYPTOAPI_BLOB)])
                            info.SerialNumber = _CRYPTOAPI_BLOB.from_buffer_copy(buf.raw[serial_off:serial_off + ctypes.sizeof(_CRYPTOAPI_BLOB)])
                            cert = crypt32.CertFindCertificateInStore(store, 0x10001, 0, 0xB0000, ctypes.byref(info), None)
                            if cert:
                                try:
                                    name_buf = ctypes.create_unicode_buffer(256)
                                    crypt32.CertGetNameStringW(cert, 4, 0, None, name_buf, len(name_buf))
                                    result = _is_netease_signer(name_buf.value)
                                finally:
                                    crypt32.CertFreeCertificateContext(cert)
                finally:
                    if msg:
                        crypt32.CryptMsgClose(msg)
                    if store:
                        crypt32.CertCloseStore(store, 0)
    except OSError:
        result = False
    if len(_signature_cache) > 64:
        _signature_cache.clear()
    _signature_cache[cache_key] = result
    return result


def trusted_uu_executable(filename):
    path = Path(filename)
    if path.name.lower() not in {"gameviewerserver.exe", "gameviewer.exe"}:
        return False
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    program_roots = [Path(os.environ[name]) for name in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)") if name in os.environ]
    if any(resolved.is_relative_to(root) or path.is_relative_to(root) for root in program_roots):
        return True
    if any(resolved.is_relative_to(root) for root in _registry_uu_roots(include_hkcu=False)):
        return True
    return verify_netease_signature(resolved)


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


# Use the standard popup creation path. A style never establishes its band.
ZBID_UIACCESS = 2
WS_EX_COMPOSITED = 0x02000000
OVERLAY_EX_STYLE = (WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED
                    | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_COMPOSITED)
_get_band = getattr(user32, "GetWindowBand", None)
if _get_band:
    _get_band.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _get_band.restype = wt.BOOL


class BandUnavailable(RuntimeError):
    pass


def window_band(hwnd):
    band = wt.DWORD()
    if _get_band and _get_band(hwnd, ctypes.byref(band)):
        return band.value
    return None


def create_overlay_popup(rect):
    left, top, right, bottom = rect
    hwnd = user32.CreateWindowExW(
        OVERLAY_EX_STYLE, "UUPrivacyOverlayWindow", "", WS_POPUP,
        left, top, right - left, bottom - top, None, None,
        kernel32.GetModuleHandleW(None), None,
    )
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    return hwnd


def probe_overlay_band():
    """Create a hidden 1x1 popup and report the band the system assigns it."""
    if not _get_band:
        return None
    try:
        hwnd = create_overlay_popup((0, 0, 1, 1))
    except OSError:
        return None
    try:
        return window_band(hwnd)
    finally:
        user32.DestroyWindow(hwnd)


class OverlayWindow:
    def __init__(self, rect):
        self.rect = rect
        if not _get_band:
            raise BandUnavailable("系统未提供窗口层级接口")
        self.memory_dc = self.surface = self.previous = None
        self.width, self.height = rect[2] - rect[0], rect[3] - rect[1]
        self.painted = False
        self.hwnd = create_overlay_popup(rect)
        band = window_band(self.hwnd)
        if band != ZBID_UIACCESS:
            self.destroy()
            if band is None:
                reason = "窗口层级读取失败"
            else:
                ui_access = current_token_ui_access()
                reason = f"自定义窗口为 Band {band}，需要 Band 2（ui_access={ui_access}）"
            raise BandUnavailable(reason)

    def prepare(self, bitmap, fit, shift=False):
        if sys.getwindowsversion().build < 19041:
            raise RuntimeError("系统版本不支持捕获排除（需要 Windows 10 2004 或更新版本）")
        if not user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE):
            raise RuntimeError("设置捕获排除失败")
        excluded = wt.DWORD(1)
        hr = dwmapi.DwmSetWindowAttribute(
            self.hwnd, DWMWA_EXCLUDED_FROM_PEEK, ctypes.byref(excluded), ctypes.sizeof(excluded)
        )
        if hr != 0:
            log.warning("设置 DWMWA_EXCLUDED_FROM_PEEK 失败 hr=0x%08x", hr & 0xFFFFFFFF)
        # Keep every pixel opaque, including green pixels in user images.
        if not user32.SetLayeredWindowAttributes(self.hwnd, 0, 255, LWA_ALPHA):
            raise ctypes.WinError(ctypes.get_last_error())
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
            # Swap only a complete frame. WM_PAINT can replay it after exposure.
            self._free_frame()
            self.memory_dc, self.surface, self.previous = memory_dc, surface, previous
            memory_dc = surface = previous = None
            _paint_windows[self.hwnd] = self
            if user32.IsWindowVisible(self.hwnd):
                self._redraw()
        finally:
            if previous:
                gdi32.SelectObject(memory_dc, previous)
            if surface:
                gdi32.DeleteObject(surface)
            if memory_dc:
                gdi32.DeleteDC(memory_dc)
            user32.ReleaseDC(None, screen_dc)

    def _free_frame(self):
        if self.previous:
            gdi32.SelectObject(self.memory_dc, self.previous)
        if self.surface:
            gdi32.DeleteObject(self.surface)
        if self.memory_dc:
            gdi32.DeleteDC(self.memory_dc)
        self.memory_dc = self.surface = self.previous = None

    def _redraw(self):
        self.painted = False
        if not user32.RedrawWindow(self.hwnd, None, None, RDW_INVALIDATE | RDW_UPDATENOW) or not self.painted:
            raise RuntimeError("覆盖窗口重绘失败")

    def show(self):
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        self._redraw()
        if not self.keep_top():
            raise RuntimeError("无法显示覆盖窗口")

    def keep_top(self):
        affinity = wt.DWORD()
        return (self.painted and user32.IsWindowVisible(self.hwnd)
                and user32.GetWindowDisplayAffinity(self.hwnd, ctypes.byref(affinity))
                and affinity.value == WDA_EXCLUDEFROMCAPTURE
                and user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                       SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                and window_band(self.hwnd) == ZBID_UIACCESS)

    def destroy(self):
        _paint_windows.pop(self.hwnd, None)
        user32.DestroyWindow(self.hwnd)
        self._free_frame()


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
        self.band_failure = None
        self.overlays = []
        self.frame_keys = []
        self.play_started_ms = 0
        self.next_frame_ms = None
        self.current_key = None
        self.status_key = None
        self.last_report = 0.0
        self.status_error_at = 0.0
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
        try:
            write_json(self.status_path, {"state": state, "detail": detail, "updated": time.time()})
        except OSError as exc:
            # 面板每秒读取状态文件，替换瞬间可能短暂占用目标文件。状态写不进去不代表替换失败；
            # 若把它升级成替换失败，就会撤下覆盖层再重建，现场屏幕跟着闪一下。
            if now - self.status_error_at > 30:
                log.warning("状态写入失败，稍后重试：%s", exc)
                self.status_error_at = now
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
            self.band_failure = None
            if self.deactivate():
                self.report("paused")
            return

        windows, unverified = find_privacy_windows(self.test_mode)
        if not windows:
            self.band_failure = None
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

        # An access denial cannot be fixed by retrying every 300 ms.
        if self.band_failure:
            self.report("native", self.band_failure)
            return
        key = (tuple(windows), layout)
        if key != self.current_key:
            if not self.deactivate():
                return
            try:
                self.prepare(layout)
            except BandUnavailable as exc:
                self.destroy_overlays()
                native = sorted({str(window_band(window.hwnd)) for window in windows})
                log.info("窗口层级校验未通过：%s，UU 原生 Band=%s", exc, ",".join(native))
                self.band_failure = str(exc)
                self.report("native", self.band_failure)
                return
            self.current_key = key
        elif not all(overlay.keep_top() for overlay, _ in self.overlays):
            self.fail("覆盖窗口失效或捕获排除已关闭")
            return
        for window in windows:
            self.park(window, monitors)
        self.report("active", f"Band 2 已验证 · 已覆盖 {len(layout)} / {len(monitors)} 块屏幕")

    def should_stop(self):
        return self.stop_path.exists() or (
            not self.test_mode and kernel32.WTSGetActiveConsoleSessionId() != self.session
        )

    def stop_reason(self) -> str:
        if self.stop_path.exists():
            return f"发现停止请求 {self.stop_path}"
        if not self.test_mode:
            active = kernel32.WTSGetActiveConsoleSessionId()
            if active != self.session:
                return f"活动控制台会话为 {active}，代理在会话 {self.session}"
        return "未知原因"

    def run(self):
        while not self.recover():
            pump_messages()
            time.sleep(0.3)
        install_window_hooks()
        try:
            next_check_ms = 0
            seen_event_seq = _win_event_seq
            last_top_ms = 0
            while True:
                now_ms = time.monotonic_ns() // 1_000_000
                try:
                    if now_ms >= next_check_ms:
                        if self.should_stop():
                            log.info("守护代理退出：%s", self.stop_reason())
                            break
                        self.tick()
                        next_check_ms = now_ms + 300
                    if self.next_frame_ms is not None and now_ms >= self.next_frame_ms:
                        self.animate(now_ms)
                    # 有别的窗口被显示/置顶时立刻把覆盖层抬回去；没有事件也每 50ms 兜底一次。
                    if self.overlays and (_win_event_seq != seen_event_seq or now_ms - last_top_ms >= 50):
                        seen_event_seq = _win_event_seq
                        last_top_ms = now_ms
                        if not all(overlay.keep_top() for overlay, _ in self.overlays):
                            raise RuntimeError("覆盖窗口失效或捕获排除已关闭")
                except (OSError, RuntimeError, ValueError) as exc:
                    self.fail(str(exc))
                    next_check_ms = now_ms + 300
                pump_messages()
                deadline = min(next_check_ms, self.next_frame_ms or next_check_ms)
                if self.overlays:
                    deadline = min(deadline, now_ms + 50)
                remaining = deadline - time.monotonic_ns() // 1_000_000
                if remaining > 0:
                    time.sleep(remaining / 1000)
        except BaseException:
            # 任何未预料的异常都要留下痕迹，否则只能看到一句 stopped。
            log.exception("守护代理异常退出")
            raise
        finally:
            while not self.deactivate():
                pump_messages()
                time.sleep(0.3)
            self.report("stopped")


# ---------------------------------------------------------------- SYSTEM 启动器
def token_ui_access(token) -> bool | None:
    value = wt.DWORD()
    returned = wt.DWORD()
    if not advapi32.GetTokenInformation(
        token, TOKEN_UIACCESS, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(returned)
    ):
        return None
    return bool(value.value)


def current_token_ui_access() -> bool | None:
    token = wt.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        return token_ui_access(token)
    finally:
        kernel32.CloseHandle(token)


def enable_privileges(names: list[str]) -> None:
    token = wt.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(),
        TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY,
        ctypes.byref(token),
    ):
        log.warning("OpenProcessToken 失败 err=%s", ctypes.get_last_error())
        return
    try:
        tp = TOKEN_PRIVILEGES()
        tp.PrivilegeCount = 0
        for name in names:
            luid = LUID()
            if advapi32.LookupPrivilegeValueW(None, name, ctypes.byref(luid)):
                tp.Privileges[tp.PrivilegeCount].Luid = luid
                tp.Privileges[tp.PrivilegeCount].Attributes = SE_PRIVILEGE_ENABLED
                tp.PrivilegeCount += 1
            else:
                log.warning("LookupPrivilegeValueW(%s) 失败 err=%s", name, ctypes.get_last_error())
        if tp.PrivilegeCount:
            ctypes.set_last_error(0)
            ok = advapi32.AdjustTokenPrivileges(token, False, ctypes.byref(tp), 0, None, None)
            err = ctypes.get_last_error()
            if not ok or err == ERROR_NOT_ALL_ASSIGNED:
                log.warning("AdjustTokenPrivileges 未完全生效 ok=%s err=%s", bool(ok), err)
    finally:
        kernel32.CloseHandle(token)


def find_winlogon_pid(session: int) -> int | None:
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == "winlogon.exe":
                pid_session = wt.DWORD()
                if (kernel32.ProcessIdToSessionId(entry.th32ProcessID, ctypes.byref(pid_session))
                        and pid_session.value == session):
                    return entry.th32ProcessID
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return None
    finally:
        kernel32.CloseHandle(snapshot)


def duplicate_primary_token_for_session(
    source_token, session: int, source_name: str, desired_access: int
) -> tuple[wt.HANDLE | None, bool]:
    dup = wt.HANDLE()
    if not advapi32.DuplicateTokenEx(
        source_token, desired_access, None, SECURITY_IMPERSONATION, TOKEN_PRIMARY, ctypes.byref(dup)
    ):
        log.error("DuplicateTokenEx(%s) 失败 err=%s", source_name, ctypes.get_last_error())
        return None, False
    sid = wt.DWORD(session)
    if not advapi32.SetTokenInformation(dup, TOKEN_SESSION_ID, ctypes.byref(sid), ctypes.sizeof(sid)):
        log.error("SetTokenInformation(TokenSessionId, %s) 失败 err=%s", source_name, ctypes.get_last_error())
        kernel32.CloseHandle(dup)
        return None, False
    ui_access = wt.DWORD(1)
    if not advapi32.SetTokenInformation(dup, TOKEN_UIACCESS, ctypes.byref(ui_access), ctypes.sizeof(ui_access)):
        log.warning("SetTokenInformation(TokenUIAccess, %s) 失败 err=%s", source_name, ctypes.get_last_error())
    actual = token_ui_access(dup)
    log.info("令牌已准备 source=%s session=%s ui_access=%s", source_name, session, actual)
    return dup, bool(actual)


def prepare_agent_token(session: int) -> tuple[wt.HANDLE | None, str, bool]:
    access = (
        TOKEN_DUPLICATE | TOKEN_ASSIGN_PRIMARY | TOKEN_QUERY
        | TOKEN_ADJUST_PRIVILEGES | TOKEN_ADJUST_SESSIONID | TOKEN_ADJUST_DEFAULT
    )
    self_dup = None
    self_token = wt.HANDLE()
    if advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), access, ctypes.byref(self_token)):
        try:
            self_dup, self_ui = duplicate_primary_token_for_session(
                self_token, session, "self", MAXIMUM_ALLOWED
            )
            if self_dup and self_ui:
                return self_dup, "self", True
        finally:
            kernel32.CloseHandle(self_token)
    else:
        log.error("OpenProcessToken(self) 失败 err=%s", ctypes.get_last_error())

    pid = find_winlogon_pid(session)
    if pid is not None:
        process = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, pid)
        if not process:
            err = ctypes.get_last_error()
            log.warning("OpenProcess(winlogon pid=%s) 失败 err=%s", pid, err)
        else:
            try:
                wtoken = wt.HANDLE()
                if advapi32.OpenProcessToken(process, access, ctypes.byref(wtoken)):
                    try:
                        wdup, wui = duplicate_primary_token_for_session(
                            wtoken, session, "winlogon", TOKEN_ALL_ACCESS
                        )
                        if wdup and wui:
                            if self_dup:
                                kernel32.CloseHandle(self_dup)
                            return wdup, "winlogon", True
                        if wdup and not self_dup:
                            self_dup = wdup
                            return self_dup, "winlogon", False
                        if wdup:
                            kernel32.CloseHandle(wdup)
                    finally:
                        kernel32.CloseHandle(wtoken)
                else:
                    log.warning("OpenProcessToken(winlogon pid=%s) 失败 err=%s", pid, ctypes.get_last_error())
            finally:
                kernel32.CloseHandle(process)
    else:
        log.warning("未找到会话 %s 的 winlogon.exe", session)

    return self_dup, ("self" if self_dup else "none"), False


def spawn_agent_in_session(session: int) -> PROCESS_INFORMATION | None:
    dup, source, ui_access = prepare_agent_token(session)
    if not dup:
        return None
    exe = sys.executable
    cmdline = ctypes.create_unicode_buffer(f'"{exe}" --agent')
    log.info("准备投放代理 exe=%s exists=%s token=%s ui_access=%s", exe, os.path.exists(exe), source, ui_access)
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(STARTUPINFOW)
    si.lpDesktop = "winsta0\\default"
    pi = PROCESS_INFORMATION()
    ok = advapi32.CreateProcessAsUserW(
        dup, None, cmdline, None, None, False,
        CREATE_UNICODE_ENVIRONMENT, None, None, ctypes.byref(si), ctypes.byref(pi),
    )
    err = ctypes.get_last_error()
    kernel32.CloseHandle(dup)
    if not ok:
        log.error("创建守护代理失败 err=%s", err)
        return None
    log.info("已在会话 %s 启动守护代理 pid=%s token=%s ui_access=%s", session, pi.dwProcessId, source, ui_access)
    return pi


HEARTBEAT_LIMIT = 30.0  # 状态文件超过这么久没有更新，就认为代理已经卡死
WATCHDOG_GRACE = 60.0   # 新代理先给足启动时间：onefile 解包、恢复遗留窗口


def agent_status_age(session: int) -> float | None:
    """读出代理状态文件的更新间隔；读不到时返回 None，交给调用方保守处理。"""
    try:
        updated = read_json(RUNTIME_DIR / f"status-{session}.json").get("updated")
        return max(0.0, time.time() - float(updated))
    except (OSError, ValueError, TypeError):
        return None


def run_launcher() -> int:
    setup_logging("launcher", RUNTIME_DIR)
    log.info("守护启动器运行")
    enable_privileges(
        ["SeTcbPrivilege", "SeAssignPrimaryTokenPrivilege", "SeIncreaseQuotaPrivilege", "SeImpersonatePrivilege"]
    )
    proc = None
    spawned_at = 0.0
    stale_checks = 0
    stop_path = RUNTIME_DIR / "stop.request"
    try:
        while True:
            if proc is not None and kernel32.WaitForSingleObject(proc.hProcess, 0) != WAIT_TIMEOUT:
                kernel32.CloseHandle(proc.hProcess)
                kernel32.CloseHandle(proc.hThread)
                proc = None
                stale_checks = 0
            if proc is not None and time.monotonic() - spawned_at > WATCHDOG_GRACE:
                # 代理进程还在，但状态文件不再更新，说明它卡在退出或绘制里。只等待进程句柄
                # 会永远等不到，必须主动结束它，才能让下一次循环重新投放。
                age = agent_status_age(session)
                stale_checks = stale_checks + 1 if age is not None and age > HEARTBEAT_LIMIT else 0
                if stale_checks >= 3:
                    log.warning("守护代理 pid=%s 已 %ss 未更新状态，结束并重新投放",
                                proc.dwProcessId, int(age))
                    kernel32.TerminateProcess(proc.hProcess, 1)
                    kernel32.WaitForSingleObject(proc.hProcess, 5000)
                    kernel32.CloseHandle(proc.hProcess)
                    kernel32.CloseHandle(proc.hThread)
                    proc = None
                    stale_checks = 0
            if proc is None:
                if stop_path.exists():
                    return 0
                session = kernel32.WTSGetActiveConsoleSessionId()
                if session != 0xFFFFFFFF:
                    spawned_at = time.monotonic()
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
    log.info("代理启动 session=%s ui_access=%s band=%s test_mode=%s",
             session, current_token_ui_access(), probe_overlay_band(), test_mode)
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
    # 退出必须让启动器立刻拿到进程结束信号。解释器收尾一旦卡住，启动器会一直以为代理还活着，
    # 守护就再也不会重启，面板则一直显示“守护代理未运行”。
    os._exit(0)
