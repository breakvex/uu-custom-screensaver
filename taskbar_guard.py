"""Read-only detection of taskbar interaction. No input hooks or windows."""

import ctypes as c
import ctypes.wintypes as w
import time

u = c.WinDLL("user32", use_last_error=True)
u.GetCursorPos.argtypes = [c.POINTER(w.POINT)]
u.WindowFromPoint.argtypes = [w.POINT]
u.WindowFromPoint.restype = w.HWND
u.GetAncestor.argtypes = [w.HWND, w.UINT]
u.GetAncestor.restype = w.HWND
u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
u.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
GA_ROOT = 2
TASKBARS = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")
PREVIEWS = ("TaskListThumbnailWnd", "TaskListThumbnailWndClass")


def pointer_target():
    pt = w.POINT()
    if not u.GetCursorPos(c.byref(pt)):
        return None
    root = u.GetAncestor(u.WindowFromPoint(pt), GA_ROOT)
    name = c.create_unicode_buffer(128)
    pid = w.DWORD()
    if root:
        u.GetClassNameW(root, name, len(name))
        u.GetWindowThreadProcessId(root, c.byref(pid))
    return pt.x, pt.y, name.value, pid.value


class TaskbarGuard:
    """Keep the native cover through the taskbar flyout's dismissal animation."""

    def __init__(self):
        self.until = 0
        self.shell_pid = 0

    def wants_native(self, monitors):
        target = pointer_target()
        if target is None:
            return True
        x, y, name, pid = target
        now = time.monotonic()
        if any(l <= x < r and t <= y < b for l, t, r, b in monitors):
            # Newer Explorer versions use a XAML popup rather than a
            # TaskListThumbnailWnd. Follow the pointer into the same shell.
            in_popup = (now < self.until and pid and pid == self.shell_pid
                        and name not in ("Progman", "WorkerW", "CabinetWClass"))
            if name in TASKBARS or name in PREVIEWS or in_popup:
                self.shell_pid = pid
                self.until = now + 0.85
        return now < self.until
