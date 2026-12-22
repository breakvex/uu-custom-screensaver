#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Settings panel and local preview for the UU privacy screensaver."""

import base64
import time
import logging
import os
import subprocess
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from playback import Playback, image_rect
from qt_displays import qt_display_ids
from storage import (APP_ID, CONFIG_LIMIT, CONTENT_DEFAULTS, MAX_EDGE, MAX_FRAMES, MAX_PIXELS,
                     MAX_SEQUENCE_PIXELS, SHARED_DIR, clean_config, monitor_settings,
                     read_bitmap, read_json, save_bitmap, write_json)

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

# Dispatch background modes before importing Qt.
if __name__ == "__main__" and IS_WINDOWS:
    if "--launcher" in sys.argv:
        from agent import run_launcher
        sys.exit(run_launcher())
    if "--agent" in sys.argv:
        from agent import run_agent
        sys.exit(run_agent(test_mode="--test-mode" in sys.argv))

if IS_WINDOWS:
    import ctypes
    import ctypes.wintypes as wt

    from agent import RUNTIME_DIR, TEST_WINDOW_CLASS, current_session, get_monitors, uu_install_roots

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSaveFile,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QImageReader,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QComboBox,
    QCheckBox,
    QSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "UU 自定义屏保"
VERSION = "1.4.0-rc9"

_data_override = os.environ.get("UU_SCREENSAVER_DATA_DIR")
CONFIG_DIR = Path(_data_override) if _data_override else (
    Path.home() / "Library" / "Application Support" / APP_ID if IS_MACOS else SHARED_DIR
)
CONFIG_PATH = CONFIG_DIR / "config.json"
LOG_PATH = CONFIG_DIR / "app.log"
LEGACY_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_ID
TASK_NAME = "UU自定义屏保守护"
STATUS_STALE = 20.0  # 代理每两秒刷新一次状态，超过这么久没动静就视为无响应
STATUS_GRACE = 30.0  # 状态文件读失败时，可以沿用的上一次结果有效期

MANAGE_TASK_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$task = '__TASK__'
$folder = Join-Path $env:ProgramFiles 'UU自定义屏保'
$runtime = Join-Path $folder 'runtime'
$protocol = Join-Path $runtime 'version-2'
$release = Join-Path $runtime 'version-3'
$stop = Join-Path $runtime 'stop.request'
$exe = Join-Path $folder 'UU自定义屏保.exe'
$src = '__EXE__'
$uninstall = __UNINSTALL__
try {
    $existing = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    if ($existing -and (Test-Path -LiteralPath $protocol)) {
        New-Item -ItemType File -Path $stop -Force | Out-Null
        for ($i = 0; $i -lt 30; $i++) {
            if ((Get-ScheduledTask -TaskName $task).State -ne 'Running') { break }
            Start-Sleep -Milliseconds 500
        }
        if ((Get-ScheduledTask -TaskName $task).State -eq 'Running' -or
            (Get-ChildItem -LiteralPath $runtime -Filter 'restore-*.json')) {
            Remove-Item -LiteralPath $stop -ErrorAction SilentlyContinue
            if ((Get-ScheduledTask -TaskName $task).State -ne 'Running') {
                Start-ScheduledTask -TaskName $task
            }
            throw 'UU 窗口仍待恢复。关闭 UU 隐私屏保后重试。'
        }
    } elseif ($existing) {
        Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
        Get-CimInstance Win32_Process -Filter "Name='UU自定义屏保.exe'" |
            Where-Object { $_.ExecutablePath -eq $exe } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    }
    if ($uninstall) {
        if ($existing) { Unregister-ScheduledTask -TaskName $task -Confirm:$false }
        Remove-Item -LiteralPath $exe -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $stop -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $protocol, $release -ErrorAction SilentlyContinue
        Write-Host '守护组件已卸载。'
        exit 0
    }

    New-Item -ItemType Directory -Force -Path $runtime | Out-Null
    if ([IO.Path]::GetFullPath($src) -ne [IO.Path]::GetFullPath($exe)) {
        for ($i = 0; $i -lt 6; $i++) {
            try { Copy-Item -LiteralPath $src -Destination $exe -Force; break }
            catch { if ($i -eq 5) { throw }; Start-Sleep -Milliseconds 500 }
        }
        $srcLib = Join-Path (Split-Path -Parent $src) '_internal'
        if (Test-Path -LiteralPath $srcLib) {
            Copy-Item -LiteralPath $srcLib -Destination (Join-Path $folder '_internal') -Recurse -Force
        }
    }
    New-Item -ItemType File -Path $protocol, $release -Force | Out-Null
    Remove-Item -LiteralPath $stop -ErrorAction SilentlyContinue
    $action = New-ScheduledTaskAction -Execute $exe -Argument '--launcher'
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Start-ScheduledTask -TaskName $task
    Write-Host '守护组件已安装。'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Read-Host '按 Enter 关闭'
    exit 1
}
"""

IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
IMAGE_FILTER = "图片 (" + " ".join("*" + suffix for suffix in IMAGE_SUFFIXES) + ")"


# ---------------------------------------------------------------- Win32 API
if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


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

    HWND_TOPMOST = wt.HWND(-1)
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040

    WDA_MONITOR = 0x1
    WDA_EXCLUDEFROMCAPTURE = 0x11

    MOD_ALT = 0x0001
    MOD_CONTROL = 0x0002
    MOD_NOREPEAT = 0x4000
    WM_HOTKEY = 0x0312
    VK_S = 0x53
    HOTKEY_ID = 0xA11

    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t


    user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint
    ]
    user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
    user32.CreateWindowExW.restype = wt.HWND
    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wt.ATOM
    user32.CreateWindowExW.argtypes = [
        wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wt.HWND, wt.HANDLE, wt.HANDLE, ctypes.c_void_p,
    ]
    user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    kernel32.GetModuleHandleW.restype = wt.HANDLE
    kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
    kernel32.CreateMutexW.restype = wt.HANDLE

_FAKE_WNDPROC = None
_NO_CAPTURE_EXCLUDE = os.environ.get("UU_OVERLAY_NO_CAPTURE_EXCLUDE") == "1"

log = logging.getLogger(APP_ID)


def setup_logging() -> None:
    log.setLevel(logging.INFO)
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            LOG_PATH, maxBytes=256 * 1024, backupCount=1, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)
    except Exception:  # noqa: BLE001
        pass
    if not getattr(sys, "frozen", False):
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(stream)


def raise_topmost(hwnd: int) -> None:
    user32.SetWindowPos(
        wt.HWND(hwnd),
        HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
    )


def exclude_from_capture(hwnd: int) -> bool:
    """让窗口不出现在屏幕捕获/远控画面里。"""
    if _NO_CAPTURE_EXCLUDE:
        return True
    if user32.SetWindowDisplayAffinity(wt.HWND(hwnd), WDA_EXCLUDEFROMCAPTURE):
        return True
    # 老系统退化为“捕获时显示为黑块”，不会把图片泄漏到远控画面
    return bool(user32.SetWindowDisplayAffinity(wt.HWND(hwnd), WDA_MONITOR))


def open_image(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    dimensions = reader.size()
    if not dimensions.isValid() or min(dimensions.width(), dimensions.height()) <= 0:
        raise ValueError(f"无法读取图片：{Path(path).name}")
    if dimensions.width() * dimensions.height() > 100_000_000:
        raise ValueError(f"图片尺寸超出支持范围：{Path(path).name}")
    return reader, dimensions


def read_frame(reader, dimensions, max_pixels):
    width, height = dimensions.width(), dimensions.height()
    scale = min(1, MAX_EDGE / max(width, height), (max_pixels / (width * height)) ** 0.5)
    scaled = QSize(max(1, int(width * scale)), max(1, int(height * scale)))
    if scaled != dimensions:
        reader.setScaledSize(scaled)
    image = reader.read()
    if image.isNull():
        raise ValueError("无法解码图片帧")
    if max(image.width(), image.height()) > MAX_EDGE or image.width() * image.height() > max_pixels:
        image = image.scaled(scaled, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return image


def cache_image(image):
    opaque = QImage(image.size(), QImage.Format_RGB32)
    if opaque.isNull():
        raise ValueError("无法分配图片缓存")
    opaque.fill(QColor("black"))
    with QPainter(opaque) as painter:
        painter.drawImage(0, 0, image)
    return save_bitmap(CONFIG_DIR, opaque.width(), opaque.height(), bytes(opaque.constBits()))


def import_images(paths):
    if len(paths) > MAX_FRAMES:
        raise ValueError(f"最多选择 {MAX_FRAMES} 张图片")
    if len(paths) > 1:
        frames = []
        for path in sorted(paths, key=lambda path: (Path(path).name.casefold(), str(path).casefold())):
            reader, dimensions = open_image(path)
            frame = read_frame(reader, dimensions, min(MAX_PIXELS, MAX_SEQUENCE_PIXELS // len(paths)))
            frames.append([cache_image(frame), 5000])
        return {"source": "slideshow", "frames": frames, "asset": frames[0][0],
                "image": f"{len(frames)} 张图片"}
    reader, dimensions = open_image(paths[0])
    name = Path(paths[0]).name
    count = reader.imageCount() if reader.format() == b"gif" else 1
    if count > MAX_FRAMES:
        raise ValueError(f"GIF 最多支持 {MAX_FRAMES} 帧")
    if count <= 1:
        asset = cache_image(read_frame(reader, dimensions, MAX_PIXELS))
        return {"source": "still", "frames": [], "asset": asset, "image": name}
    frames = []
    for _ in range(count):
        image = read_frame(reader, dimensions, MAX_SEQUENCE_PIXELS // count)
        delay = reader.nextImageDelay()
        frames.append([cache_image(image), min(600_000, max(40, delay or 100))])
    return {"source": "gif", "frames": frames, "asset": frames[0][0], "image": name}


def cached_pixmap(asset):
    if not asset:
        return QPixmap()
    try:
        width, height, pixels = read_bitmap(CONFIG_DIR, asset)
        image = QImage(pixels, width, height, width * 4, QImage.Format_RGB32)
        return QPixmap.fromImage(image)
    except (OSError, ValueError) as exc:
        log.warning("读取缓存失败：%s", exc)
        return QPixmap()


def installed_uu_version():
    candidates = []
    for root in uu_install_roots(include_hkcu=True):
        candidates.append(root / "bin" / "GameViewer.exe")
        candidates.append(root / "GameViewer.exe")
    for executable in candidates:
        if not executable.is_file():
            continue
        version = ctypes.WinDLL("version", use_last_error=True)
        size = version.GetFileVersionInfoSizeW(str(executable), None)
        if not size:
            continue
        data = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(str(executable), 0, size, data):
            continue
        address, length = ctypes.c_void_p(), wt.UINT()
        if version.VerQueryValueW(data, "\\", ctypes.byref(address), ctypes.byref(length)) and length.value >= 16:
            fixed = ctypes.cast(address, ctypes.POINTER(wt.DWORD))
            major_minor, build_rev = fixed[2:4]
            return f"{major_minor >> 16}.{major_minor & 65535}.{build_rev >> 16}.{build_rev & 65535}"
    return ""


def monitor_menu_entries(displays):
    """单屏只保留「默认 · 全部屏幕」；多屏才展开各屏幕选项。"""
    if len(displays) <= 1:
        return [("默认 · 全部屏幕", "")]
    items = [("默认 · 全部屏幕", "")]
    secondary = 2
    has_primary = any(is_primary for _, _, is_primary in displays)
    for idx, (size_text, key, is_primary) in enumerate(displays, start=1):
        if has_primary:
            label = f"主屏  ({size_text})" if is_primary else f"副屏 {secondary}  ({size_text})"
            if not is_primary:
                secondary += 1
        else:
            label = f"屏幕 {idx}  ({size_text})"
        items.append((label, key))
    return items


def load_config():
    try:
        legacy = LEGACY_DIR / "config.json"
        source = legacy if IS_WINDOWS and not _data_override and not CONFIG_PATH.exists() and legacy.exists() else CONFIG_PATH
        cfg = clean_config(read_json(source, limit=CONFIG_LIMIT))
        if cfg["image"] and not cfg["asset"]:
            try:
                cfg.update(import_images([cfg["image"]]))
                write_json(CONFIG_PATH, cfg, limit=CONFIG_LIMIT)
            except (OSError, ValueError) as exc:
                log.warning("旧图片需要重新选择：%s", exc)
        return cfg
    except FileNotFoundError:
        return clean_config({})
    except (OSError, ValueError) as exc:
        log.warning("读取配置失败：%s", exc)
        return clean_config({})


def application_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --silent'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{Path(__file__).resolve()}" --silent'


def apply_auto_start(enable: bool) -> bool:
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enable:
                winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, application_command())
            else:
                try:
                    winreg.DeleteValue(key, APP_ID)
                except FileNotFoundError:
                    pass
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("设置开机启动失败: %s", exc)
        return False


def auto_start_enabled() -> bool:
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.QueryValueEx(key, APP_ID)
        return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- 覆盖窗口
class OverlayWindow(QWidget):
    def __init__(self, pixmap: QPixmap, playback: Playback):
        super().__init__(
            None,
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool,
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.BlankCursor)
        self._pixmap = pixmap
        self.playback = playback
        self.frame_key = (playback.assets[0], (0, 0))
        self._affinity_ok: bool | None = None
        self._click_cb = None
        if IS_MACOS:
            self.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)
            self.escape = QShortcut(QKeySequence(Qt.Key_Escape), self)

    def set_click_handler(self, callback) -> None:
        self._click_cb = callback
        if IS_MACOS and callback is not None:
            self.escape.activated.connect(callback)

    def set_clickable(self, on: bool) -> None:
        """预览时允许点击窗口退出，平时保持鼠标穿透。"""
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not on)
        if IS_WINDOWS:
            self.setWindowFlag(Qt.WindowTransparentForInput, not on)
        self.setCursor(Qt.PointingHandCursor if on else Qt.BlankCursor)

    def mousePressEvent(self, event) -> None:
        if self._click_cb:
            self._click_cb()
        super().mousePressEvent(event)

    def show_on_screen(self, screen) -> None:
        if IS_MACOS:
            self.winId()
            self.windowHandle().setScreen(screen)
        self.setGeometry(screen.geometry())
        self.show()
        if IS_WINDOWS:
            hwnd = int(self.winId())
            self._affinity_ok = exclude_from_capture(hwnd)
            raise_topmost(hwnd)
        self.raise_()
        if IS_MACOS and self._click_cb:
            self.activateWindow()

    def advance(self, elapsed_ms):
        asset, offset, delay = self.playback.sample(elapsed_ms)
        if (asset, offset) != self.frame_key:
            if asset != self.frame_key[0]:
                pixmap = cached_pixmap(asset)
                if pixmap.isNull():
                    raise ValueError("无法读取预览帧")
                self._pixmap = pixmap
            self.frame_key = asset, offset
            self.update()
        return delay

    def paintEvent(self, _event) -> None:
        dpr = self.devicePixelRatioF()
        x, y, width, height = image_rect(
            self._pixmap.width(), self._pixmap.height(), round(self.width() * dpr),
            round(self.height() * dpr), self.playback.fit, self.playback.shift, self.frame_key[1],
        )
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), QColor("black"))
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(QRectF(x / dpr, y / dpr, width / dpr, height / dpr),
                               self._pixmap, QRectF(self._pixmap.rect()))


# ---------------------------------------------------------------- 监控器
class OverlayManager(QObject):
    def __init__(self):
        super().__init__()
        self.windows = []
        self.visible = False
        self.cfg = clean_config({})
        self.target = ""
        self.clickable = False
        self.on_click = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self.refresh)
        app.screenRemoved.connect(self.refresh)

    def show_all(self, cfg, target="", clickable=False):
        self.cfg, self.target, self.clickable = cfg, target, clickable
        self.visible = True
        self.refresh()

    def hide_all(self):
        self.visible = False
        self.refresh()

    def refresh(self, _screen=None):
        self.timer.stop()
        for window in self.windows:
            window.close()
            window.deleteLater()
        self.windows.clear()
        if not self.visible:
            return
        screens = QGuiApplication.screens()
        if IS_WINDOWS:
            try:
                by_position = {monitor.rect[:2]: monitor.name for monitor in get_monitors()}
            except RuntimeError:
                by_position = {}
            displays = []
            for screen in screens:
                origin = screen.geometry().topLeft()
                displays.append((screen, by_position.get((origin.x(), origin.y()), ""), ""))
        else:
            displays = qt_display_ids(screens)
        pixmaps = {}
        for screen, monitor, _ in displays:
            if self.target and self.target != monitor:
                continue
            entry = monitor_settings(self.cfg, monitor)
            playback = Playback.from_settings(entry)
            if not entry["covered"] or not playback.assets:
                continue
            asset = playback.assets[0]
            if asset not in pixmaps:
                pixmaps[asset] = cached_pixmap(asset)
            if pixmaps[asset].isNull():
                continue
            window = OverlayWindow(pixmaps[asset], playback)
            window.set_click_handler(self.on_click if self.clickable else None)
            window.set_clickable(self.clickable)
            window.show_on_screen(screen)
            self.windows.append(window)
        self.started_ms = time.monotonic_ns() // 1_000_000
        self.advance()

    def advance(self):
        elapsed_ms = time.monotonic_ns() // 1_000_000 - self.started_ms
        try:
            delays = [delay for window in self.windows if (delay := window.advance(elapsed_ms)) is not None]
        except ValueError:
            if self.clickable and self.on_click:
                self.on_click()
            else:
                self.hide_all()
            return
        if delays:
            self.timer.start(min(delays))


# ---------------------------------------------------------------- 界面组件
ACCENT = "#30D158"
BG_WINDOW = "#141416"
BG_CARD = "#1E1E21"


def _draw_oled_glass(painter: QPainter, rect: QRectF) -> None:
    """深邃玻璃质感的纯黑 OLED 背景，避免变成一块死黑矩形。"""
    painter.fillRect(rect, QColor("#09090B"))
    silk = QLinearGradient(rect.topLeft(), rect.bottomRight())
    silk.setColorAt(0.0, QColor(255, 255, 255, 22))
    silk.setColorAt(0.32, QColor(255, 255, 255, 5))
    silk.setColorAt(0.65, QColor(255, 255, 255, 0))
    silk.setColorAt(1.0, QColor(120, 140, 180, 12))
    painter.fillRect(rect, silk)
    glow = QRadialGradient(
        QPointF(rect.center().x(), rect.top() + rect.height() * 0.42),
        rect.width() * 0.48,
    )
    glow.setColorAt(0.0, QColor(255, 255, 255, 16))
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(rect, glow)


class ImageDropArea(QFrame):
    """一体式预览卡内的全宽无边框画布（支持点击与拖拽）。"""

    clicked = Signal()
    filesDropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("BleedCanvas")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._pixmap = QPixmap()
        self._hover = False
        self._dragging = False
        self._file_name = ""
        self._fit = "stretch"
        self._covered = True

    def set_image(self, pixmap, name, fit="stretch", badge="", covered=True, aspect=16 / 9):
        del badge, aspect
        self._pixmap = pixmap
        self._file_name = name
        self._fit = fit
        self._covered = covered
        self.update()

    def set_fit(self, fit):
        self._fit = fit
        self.update()

    def has_image(self) -> bool:
        return not self._pixmap.isNull()

    def _is_pure_black(self) -> bool:
        if self._pixmap.isNull():
            return False
        if self._file_name == "纯黑背景":
            return True
        if self._pixmap.width() <= 2 and self._pixmap.height() <= 2:
            return self._pixmap.toImage().pixelColor(0, 0) == QColor(0, 0, 0)
        return False

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def dragEnterEvent(self, event) -> None:
        if any(url.toLocalFile().lower().endswith(IMAGE_SUFFIXES) for url in event.mimeData().urls()):
            self._dragging = True
            self.update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._dragging = False
        self.update()
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.toLocalFile().lower().endswith(IMAGE_SUFFIXES)]
        if paths:
            self.filesDropped.emit(paths)
            event.acceptProposedAction()

    def _draw_upload_icon(self, painter: QPainter, center: QPointF, color: QColor) -> None:
        painter.save()
        painter.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        cx, cy = center.x(), center.y()
        painter.drawRoundedRect(QRectF(cx - 15, cy - 11, 30, 22), 5, 5)
        painter.drawEllipse(QPointF(cx - 6.5, cy - 3.5), 2.2, 2.2)
        mount = QPainterPath()
        mount.moveTo(cx - 11, cy + 7.5)
        mount.lineTo(cx - 3.5, cy + 0.5)
        mount.lineTo(cx + 2, cy + 5.5)
        mount.lineTo(cx + 6.5, cy - 0.5)
        mount.lineTo(cx + 11, cy + 7.5)
        painter.drawPath(mount)
        painter.restore()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(self.rect())

        if self._dragging:
            _draw_oled_glass(painter, rect)
            painter.fillRect(rect, QColor(10, 132, 255, 52))
            font = painter.font()
            font.setPointSize(11)
            font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(rect, Qt.AlignCenter, "松开应用")
            painter.setPen(QPen(QColor(10, 132, 255, 220), 2.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(rect.adjusted(1, 1, -1, -1))
            painter.end()
            return

        if not self._pixmap.isNull():
            if self._is_pure_black():
                _draw_oled_glass(painter, rect)
            else:
                painter.fillRect(rect, QColor("#070709"))
                x, y, w, h = image_rect(
                    self._pixmap.width(), self._pixmap.height(),
                    round(rect.width()), round(rect.height()),
                    self._fit, False, (0, 0),
                )
                painter.drawPixmap(QRectF(x, y, w, h), self._pixmap, QRectF(self._pixmap.rect()))
            if not self._covered:
                painter.fillRect(rect, QColor(0, 0, 0, 140))
                font = painter.font()
                font.setPointSize(10)
                font.setWeight(QFont.Medium)
                painter.setFont(font)
                painter.setPen(QColor(255, 255, 255, 195))
                painter.drawText(rect, Qt.AlignCenter, "未覆盖")
        else:
            _draw_oled_glass(painter, rect)
            tint = QColor(255, 255, 255, 215) if self._hover else QColor(235, 235, 245, 125)
            self._draw_upload_icon(painter, QPointF(rect.center().x(), rect.center().y() - 14), tint)
            font = painter.font()
            font.setPointSize(10)
            font.setWeight(QFont.Medium)
            painter.setFont(font)
            painter.setPen(QColor("#FFFFFF") if self._hover else QColor(235, 235, 245, 170))
            painter.drawText(rect.adjusted(0, 16, 0, 16), Qt.AlignCenter, "选择或拖入图片")

        if self._hover:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
            painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        else:
            # Keep the parent card's 1px vertical hairline continuous along left & right edges
            painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
            painter.drawLine(QPointF(0.5, 0), QPointF(0.5, rect.height()))
            painter.drawLine(QPointF(rect.width() - 0.5, 0), QPointF(rect.width() - 0.5, rect.height()))
        painter.end()


class ToggleSwitch(QAbstractButton):
    """Apple 风格极简胶囊开关（36×20，绿色开启态）。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(36, 20)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knobPosition", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate_to)

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, value: float) -> None:
        self._pos = value
        self.update()

    knobPosition = Property(float, _get_knob, _set_knob)

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        self._anim.stop()
        self._pos = 1.0 if checked else 0.0
        self.update()

    def _animate_to(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(36, 20)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        off_c = QColor(255, 255, 255, 38)
        on_c = QColor(ACCENT)
        t = self._pos
        color = QColor(
            round(off_c.red() + (on_c.red() - off_c.red()) * t),
            round(off_c.green() + (on_c.green() - off_c.green()) * t),
            round(off_c.blue() + (on_c.blue() - off_c.blue()) * t),
            round(off_c.alpha() + (on_c.alpha() - off_c.alpha()) * t),
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), (h - 1) / 2, (h - 1) / 2)

        knob_d = 15.5
        x = 2.5 + (w - knob_d - 5.0) * t
        y = (h - knob_d) / 2.0
        painter.setBrush(QColor(0, 0, 0, 58))
        painter.drawEllipse(QRectF(x, y + 0.6, knob_d, knob_d))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, y, knob_d, knob_d))
        painter.end()


class SegmentedControl(QWidget):
    """极简分段控制器（184×28）。"""

    currentChanged = Signal(str)

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self._items = list(items)
        self._current = 0
        self._thumb_x = 0.0
        self._hover_idx = -1
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFixedSize(184, 28)
        self._anim = QPropertyAnimation(self, b"thumbIndex", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_thumb(self) -> float:
        return self._thumb_x

    def _set_thumb(self, val: float) -> None:
        self._thumb_x = val
        self.update()

    thumbIndex = Property(float, _get_thumb, _set_thumb)

    def current_key(self) -> str:
        return self._items[self._current][0]

    def set_current(self, key: str, animate: bool = True) -> None:
        for idx, (item_key, _) in enumerate(self._items):
            if item_key == key:
                self._current = idx
                self._anim.stop()
                if animate and self.isVisible():
                    self._anim.setStartValue(self._thumb_x)
                    self._anim.setEndValue(float(idx))
                    self._anim.start()
                else:
                    self._thumb_x = float(idx)
                    self.update()
                return

    def _idx_at(self, x: float) -> int:
        if not self._items:
            return -1
        seg_w = max(1.0, (self.width() - 4) / len(self._items))
        return max(0, min(len(self._items) - 1, int((x - 2) / seg_w)))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        idx = self._idx_at(event.position().x())
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover_idx = -1
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            idx = self._idx_at(event.position().x())
            if idx != self._current:
                key = self._items[idx][0]
                self.set_current(key, animate=True)
                self.currentChanged.emit(key)
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        n = len(self._items)
        if not n:
            painter.end()
            return
        painter.setBrush(QColor(0, 0, 0, 82))
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1))
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)

        seg_w = (self.width() - 4) / n
        thumb = QRectF(2 + self._thumb_x * seg_w, 2, seg_w, self.height() - 4)
        painter.setBrush(QColor("#3F3F45"))
        painter.setPen(QPen(QColor(255, 255, 255, 34), 1))
        painter.drawRoundedRect(thumb, 6, 6)

        font = painter.font()
        font.setPointSize(9)
        for idx, (_key, label) in enumerate(self._items):
            cell = QRectF(2 + idx * seg_w, 0, seg_w, self.height())
            active = idx == self._current
            font.setWeight(QFont.DemiBold if active else QFont.Medium)
            painter.setFont(font)
            if active:
                painter.setPen(QColor("#FFFFFF"))
            elif idx == self._hover_idx:
                painter.setPen(QColor(235, 235, 245, 215))
            else:
                painter.setPen(QColor(235, 235, 245, 140))
            painter.drawText(cell, Qt.AlignCenter, label)
        painter.end()


class AppleComboBox(QComboBox):
    """内嵌在预览卡顶栏的无边框下拉菜单；仅单项时隐藏箭头。"""

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.count() <= 1:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx = self.width() - 10
        cy = self.height() / 2
        pen = QPen(QColor(235, 235, 245, 170), 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        ch = QPainterPath()
        ch.moveTo(cx - 3.2, cy - 1.5)
        ch.lineTo(cx, cy + 1.8)
        ch.lineTo(cx + 3.2, cy - 1.5)
        painter.drawPath(ch)
        painter.end()


class AppleSpinBox(QSpinBox):
    """极简微调上下箭头（macOS stepper 风格）。"""

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        cx = self.width() - 10
        cy = self.height() / 2
        pen = QPen(QColor(235, 235, 245, 175), 1.25, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        up = QPainterPath()
        up.moveTo(cx - 2.6, cy - 1.9)
        up.lineTo(cx, cy - 4.5)
        up.lineTo(cx + 2.6, cy - 1.9)
        down = QPainterPath()
        down.moveTo(cx - 2.6, cy + 1.9)
        down.lineTo(cx, cy + 4.5)
        down.lineTo(cx + 2.6, cy + 1.9)
        painter.drawPath(up)
        painter.drawPath(down)
        painter.end()


class Hairline(QFrame):
    def __init__(self, full: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("FullLine" if full else "Line")
        self.setFixedHeight(1)


class SettingsRow(QWidget):
    """单行极简设置条目：左标题，右状态/控件（无多余副标题）。"""

    def __init__(self, title: str, control: QWidget, extra: QWidget | None = None, parent=None):
        super().__init__(parent)
        self.setFixedHeight(42)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(10)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("RowName")
        row.addWidget(self.title_label)
        row.addStretch(1)
        if extra is not None:
            row.addWidget(extra, 0, Qt.AlignVCenter)
        row.addWidget(control, 0, Qt.AlignVCenter | Qt.AlignRight)


class SectionCard(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)


class StatusPill(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StatusPill")
        self._dot_color = QColor("#8E8E93")
        self.set_state("idle", "待机")

    def set_state(self, state: str, text: str) -> None:
        colors = {
            "active": "#30D158",
            "preview": "#0A84FF",
            "paused": "#FF9F0A",
            "idle": "#8E8E93",
        }
        self._dot_color = QColor(colors.get(state, "#8E8E93"))
        self.setProperty("state", state)
        self.setText(text)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._dot_color)
        painter.drawEllipse(QRectF(10, (self.height() - 6.5) / 2, 6.5, 6.5))
        painter.end()


def make_app_icon(size: int = 256) -> QIcon:
    """Logo 2：斜切双面屏（深空黑 Squircle + 几何分割显示器）。"""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    pad = size * 0.04
    r = QRectF(pad, pad, size - pad * 2, size - pad * 2)
    cx, cy, w = r.center().x(), r.center().y(), r.width()
    rad = w * 0.225

    bg = QLinearGradient(r.topLeft(), r.bottomLeft())
    bg.setColorAt(0.0, QColor("#2E2E33"))
    bg.setColorAt(0.6, QColor("#18181B"))
    bg.setColorAt(1.0, QColor("#101012"))
    p.setPen(Qt.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(r, rad, rad)

    rim = QLinearGradient(r.topLeft(), r.bottomLeft())
    rim.setColorAt(0.0, QColor(255, 255, 255, 76))
    rim.setColorAt(0.5, QColor(255, 255, 255, 16))
    rim.setColorAt(1.0, QColor(255, 255, 255, 10))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(rim, max(0.8, w * 0.015)))
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)

    scr = QRectF(cx - w * 0.29, cy - w * 0.20, w * 0.58, w * 0.40)
    sr = w * 0.068
    clip = QPainterPath()
    clip.addRoundedRect(scr, sr, sr)
    p.save()
    p.setClipPath(clip)
    p.fillRect(scr, QColor("#0B0B0D"))
    lit = QPainterPath()
    lit.moveTo(scr.left(), scr.top())
    lit.lineTo(scr.left() + scr.width() * 0.66, scr.top())
    lit.lineTo(scr.left() + scr.width() * 0.34, scr.bottom())
    lit.lineTo(scr.left(), scr.bottom())
    lit.closeSubpath()
    lg = QLinearGradient(scr.topLeft(), scr.bottomRight())
    lg.setColorAt(0.0, QColor("#FFFFFF"))
    lg.setColorAt(1.0, QColor("#BDBDC7"))
    p.fillPath(lit, lg)
    p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 225), max(1.1, w * 0.038)))
    p.drawRoundedRect(scr, sr, sr)
    p.end()
    return QIcon(pix)


# ---------------------------------------------------------------- 主窗口
class MainWindow(QWidget):
    def __init__(self, cfg: dict, overlays: OverlayManager):
        super().__init__(None)
        self.cfg = cfg
        self.overlays = overlays
        self.previewing = False
        self.manual_on = False
        self.quitting = False
        self.uu_version = installed_uu_version() if IS_WINDOWS else ""

        self.setObjectName("MainWindow")
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_app_icon())
        avail = QGuiApplication.primaryScreen().availableGeometry()
        width = 480
        self.setFixedWidth(width)
        self.setStyleSheet(STYLE)
        self.setFocusPolicy(Qt.ClickFocus)

        self._build_ui()
        self._load_into_ui()
        self.adjustSize()
        self.move(
            avail.x() + (avail.width() - self.width()) // 2,
            avail.y() + (avail.height() - self.height()) // 2,
        )
        self.setFocus()

        self.overlays.on_click = self._exit_preview


        self.tray = self._build_tray()
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._load_monitors)
        app.screenRemoved.connect(self._load_monitors)
        if IS_WINDOWS:
            self.status_timer = QTimer(self)
            self.status_timer.timeout.connect(self._refresh_status)
            self.status_timer.start(1000)

    # ------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 18)
        root.setSpacing(14)

        # Unified Preview Card (selector bar + bleed canvas + action bar)
        preview_card = SectionCard()
        pl = QVBoxLayout(preview_card)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)

        top_bar = QWidget()
        top_bar.setFixedHeight(42)
        tl = QHBoxLayout(top_bar)
        tl.setContentsMargins(14, 0, 10, 0)
        tl.setSpacing(6)
        self.monitor_selector = AppleComboBox()
        self.monitor_selector.setObjectName("InlineCombo")
        self.monitor_selector.setAccessibleName("选择显示器")
        self.monitor_selector.setFixedHeight(26)
        self.monitor_selector.currentIndexChanged.connect(self._load_image_selection)
        tl.addWidget(self.monitor_selector)
        self.reset_monitor_btn = QPushButton("重置")
        self.reset_monitor_btn.setObjectName("Ghost")
        self.reset_monitor_btn.setFixedHeight(26)
        self.reset_monitor_btn.setCursor(Qt.PointingHandCursor)
        self.reset_monitor_btn.setToolTip("恢复为默认设置")
        self.reset_monitor_btn.clicked.connect(self.reset_monitor)
        tl.addWidget(self.reset_monitor_btn)
        tl.addStretch(1)
        self.black_btn = QPushButton("纯黑")
        self.black_btn.setObjectName("Ghost")
        self.black_btn.setFixedHeight(26)
        self.black_btn.setCursor(Qt.PointingHandCursor)
        self.black_btn.setToolTip("设为纯黑 OLED 背景")
        self.black_btn.clicked.connect(self.use_black_preset)
        tl.addWidget(self.black_btn)
        if IS_WINDOWS or IS_MACOS:
            self.export_btn = QPushButton("导出")
            self.export_btn.setObjectName("Ghost")
            self.export_btn.setFixedHeight(26)
            self.export_btn.setCursor(Qt.PointingHandCursor)
            self.export_btn.setToolTip("导出当前配置的首帧 PNG")
            self.export_btn.clicked.connect(self.export_uu_image)
            tl.addWidget(self.export_btn)
        pl.addWidget(top_bar)

        pl.addWidget(Hairline(full=True))

        self.drop_area = ImageDropArea()
        self.drop_area.clicked.connect(self.choose_image)
        self.drop_area.filesDropped.connect(self.set_images)
        pl.addWidget(self.drop_area)

        pl.addWidget(Hairline(full=True))

        bot_bar = QWidget()
        bot_bar.setFixedHeight(46)
        bl = QHBoxLayout(bot_bar)
        bl.setContentsMargins(14, 0, 12, 0)
        bl.setSpacing(8)
        self.status_pill = StatusPill()
        bl.addWidget(self.status_pill, 0, Qt.AlignVCenter)
        bl.addStretch(1)
        self.preview_btn = QPushButton("预览")
        self.preview_btn.setObjectName("Mini")
        self.preview_btn.setFixedHeight(28)
        self.preview_btn.setCursor(Qt.PointingHandCursor)
        self.preview_btn.setToolTip("预览（Ctrl+Alt+S 手动切换）")
        self.preview_btn.clicked.connect(self.preview)
        bl.addWidget(self.preview_btn)
        self.pick_btn = QPushButton("选择图片")
        self.pick_btn.setObjectName("Primary")
        self.pick_btn.setFixedHeight(28)
        self.pick_btn.setCursor(Qt.PointingHandCursor)
        self.pick_btn.setToolTip("选择图片、GIF 或多张图片轮播")
        self.pick_btn.clicked.connect(self.choose_image)
        bl.addWidget(self.pick_btn)
        pl.addWidget(bot_bar)

        root.addWidget(preview_card)

        # Single compact settings card (no inline descriptions)
        card = SectionCard()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        self.fit_control = SegmentedControl((
            ("cover", "填满"),
            ("contain", "完整"),
            ("stretch", "拉伸"),
        ))
        self.fit_control.currentChanged.connect(self.set_fit)
        cl.addWidget(SettingsRow("显示方式", self.fit_control))

        self.cover_line = Hairline()
        cl.addWidget(self.cover_line)
        self.cover_box = ToggleSwitch()
        self.cover_box.toggled.connect(lambda covered: self._set_selection(covered=covered))
        self.cover_row = SettingsRow("覆盖此屏" if IS_WINDOWS else "预览此屏", self.cover_box)
        cl.addWidget(self.cover_row)

        self.interval_line = Hairline()
        cl.addWidget(self.interval_line)
        self.slide_interval = AppleSpinBox()
        self.slide_interval.setRange(1, 300)
        self.slide_interval.setSuffix(" 秒")
        self.slide_interval.setKeyboardTracking(False)
        self.slide_interval.setFixedSize(78, 26)
        self.slide_interval.setAlignment(Qt.AlignCenter)
        self.slide_interval.valueChanged.connect(lambda interval: self._set_selection(interval=interval))
        self.interval_row = SettingsRow("轮播间隔", self.slide_interval)
        cl.addWidget(self.interval_row)

        cl.addWidget(Hairline())
        self.shift_box = ToggleSwitch()
        self.shift_box.setToolTip("每分钟微移约 2px 防烧屏")
        self.shift_box.toggled.connect(lambda shift: self._set_selection(shift=shift))
        cl.addWidget(SettingsRow("OLED 位移", self.shift_box))

        if IS_WINDOWS:
            cl.addWidget(Hairline())
            self.enable_box = ToggleSwitch()
            self.enable_box.setToolTip("UU 隐私屏保开启时自动替换")
            self.enable_box.toggled.connect(self.set_enabled)
            cl.addWidget(SettingsRow("自动替换", self.enable_box))

            cl.addWidget(Hairline())
            self.autostart_box = ToggleSwitch()
            self.autostart_box.setToolTip("登录系统后静默驻留托盘")
            self.autostart_box.toggled.connect(self.set_auto_start)
            cl.addWidget(SettingsRow("开机启动", self.autostart_box))

            cl.addWidget(Hairline())
            self.service_label = QLabel("检查中")
            self.service_label.setObjectName("Muted")
            self.service_btn = QPushButton("安装")
            self.service_btn.setObjectName("Mini")
            self.service_btn.setFixedHeight(25)
            self.service_btn.setCursor(Qt.PointingHandCursor)
            self.service_btn.clicked.connect(self.toggle_service)
            cl.addWidget(SettingsRow("守护组件", self.service_btn, extra=self.service_label))

        root.addWidget(card)

        # Error/notice line shown only when needed (hidden in normal state)
        self.footer_hint = QLabel("")
        self.footer_hint.setObjectName("Notice")
        self.footer_hint.setWordWrap(True)
        self.footer_hint.setVisible(False)
        self._notice_until = 0.0
        root.addWidget(self.footer_hint)

    def _build_tray(self) -> QSystemTrayIcon | None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(make_app_icon(), self)
        tray.setToolTip(APP_NAME)
        menu = QMenu()
        act_show = QAction("打开面板", self)
        act_show.triggered.connect(self.show_panel)
        act_preview = QAction("预览（点屏幕退出）", self)
        act_preview.triggered.connect(self.preview)
        act_quit = QAction("退出", self)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_show)
        menu.addAction(act_preview)
        if IS_WINDOWS:
            act_toggle = QAction("暂停 / 启用替换", self)
            act_toggle.triggered.connect(self.toggle_enabled)
            menu.addAction(act_toggle)
        menu.addSeparator()
        menu.addAction(act_quit)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self.show_panel()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        tray.show()
        return tray

    def _load_into_ui(self):
        self._load_monitors()
        if IS_WINDOWS:
            self.enable_box.blockSignals(True)
            self.enable_box.setChecked(self.cfg["enabled"])
            self.enable_box.blockSignals(False)
            self.autostart_box.blockSignals(True)
            self.autostart_box.setChecked(auto_start_enabled())
            self.autostart_box.blockSignals(False)
            runtime = CONFIG_DIR / "runtime" if _data_override else RUNTIME_DIR
            self.status_path = runtime / f"status-{current_session()}.json"
            self._last_status = {}
            self.refresh_service_status()
        self._refresh_status()

    def _load_monitors(self, _screen=None):
        selected = self.monitor_selector.currentData()
        entries = []
        self._monitor_aspects = {"": 16 / 9}
        if IS_WINDOWS:
            try:
                for monitor in get_monitors():
                    left, top, right, bottom = monitor.rect
                    w, h = max(1, right - left), max(1, bottom - top)
                    entries.append((f"{w} × {h}", monitor.name, left == 0 and top == 0))
                    self._monitor_aspects[monitor.name] = w / h
            except RuntimeError:
                pass
        else:
            primary = QGuiApplication.primaryScreen()
            for screen, key, _label in qt_display_ids(QGuiApplication.screens()):
                dpr = screen.devicePixelRatio()
                size = screen.size()
                w, h = max(1, round(size.width() * dpr)), max(1, round(size.height() * dpr))
                entries.append((f"{w} × {h}", key, screen == primary))
                self._monitor_aspects[key] = w / h
        if len(entries) == 1:
            self._monitor_aspects[""] = self._monitor_aspects[entries[0][1]]
        menu_items = monitor_menu_entries(entries)
        self.monitor_selector.blockSignals(True)
        self.monitor_selector.clear()
        for label, key in menu_items:
            self.monitor_selector.addItem(label, key)
        multi = len(menu_items) > 1
        self.monitor_selector.setEnabled(multi)
        self.monitor_selector.setCursor(Qt.PointingHandCursor if multi else Qt.ArrowCursor)
        self.monitor_selector.setCurrentIndex(max(0, self.monitor_selector.findData(selected)))
        self.monitor_selector.blockSignals(False)
        self._load_image_selection()

    def _load_image_selection(self, _index=None):
        monitor = self.monitor_selector.currentData() or ""
        override = self.cfg["monitors"].get(monitor)
        entry = override or self.cfg
        pix = cached_pixmap(entry["asset"])
        aspect = self._monitor_aspects.get(monitor, 16 / 9)
        self.drop_area.set_image(pix, entry["image"], entry["fit"], "", entry["covered"], aspect)
        self.fit_control.set_current(entry["fit"])
        self.reset_monitor_btn.setVisible(bool(override))
        show_cover = bool(monitor)
        self.cover_line.setVisible(show_cover)
        self.cover_row.setVisible(show_cover)
        for widget, setter, value in (
            (self.cover_box, self.cover_box.setChecked, entry["covered"]),
            (self.shift_box, self.shift_box.setChecked, entry["shift"]),
            (self.slide_interval, self.slide_interval.setValue, entry["interval"]),
        ):
            widget.blockSignals(True)
            setter(value)
            widget.blockSignals(False)
        show_interval = entry["source"] == "slideshow"
        self.interval_line.setVisible(show_interval)
        self.interval_row.setVisible(show_interval)
        if IS_WINDOWS or IS_MACOS:
            self.export_btn.setEnabled(self.drop_area.has_image())
        if pix.isNull():
            meta = "未选择图片"
        elif entry["image"] == "纯黑背景":
            meta = "纯黑" if entry["covered"] else "纯黑 · 未覆盖"
        elif entry["source"] == "gif":
            meta = f"{entry['image']} · {len(entry['frames'])} 帧"
        elif entry["source"] == "slideshow":
            meta = f"{len(entry['frames'])} 张图片"
        else:
            meta = f"{entry['image']} · {pix.width()}×{pix.height()}"
        self._media_meta = meta
        if not IS_WINDOWS or hasattr(self, "status_path"):
            self._refresh_status()
        self.adjustSize()

    def _update_config(self, config):
        try:
            write_json(CONFIG_PATH, config, limit=CONFIG_LIMIT)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, APP_NAME, f"设置保存失败：{exc}")
            return False
        self.cfg = config
        return True

    def _set_selection(self, **changes):
        cfg = clean_config(self.cfg)
        monitor = self.monitor_selector.currentData() or ""
        entry = {key: monitor_settings(cfg, monitor)[key] for key in CONTENT_DEFAULTS}
        entry.update(changes)
        if monitor:
            cfg["monitors"][monitor] = entry
        else:
            cfg.update(entry)
        self._update_config(cfg)
        self._load_image_selection()
        self._apply_visibility()
        self._refresh_status()

    def reset_monitor(self):
        cfg = clean_config(self.cfg)
        cfg["monitors"].pop(self.monitor_selector.currentData(), None)
        self._update_config(cfg)
        self._load_image_selection()
        self._apply_visibility()

    def choose_image(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择图片、GIF 或幻灯片", str(Path.home()), IMAGE_FILTER)
        if paths:
            self.set_images(paths)

    def use_black_preset(self):
        try:
            asset = save_bitmap(CONFIG_DIR, 1, 1, bytes((0, 0, 0, 255)))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, APP_NAME, f"无法保存纯黑背景：{exc}")
            return
        self._set_selection(image="纯黑背景", asset=asset, source="still", frames=[])

    def set_images(self, paths):
        try:
            media = import_images(paths)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        self._set_selection(**media)

    def export_uu_image(self):
        entry = monitor_settings(self.cfg, self.monitor_selector.currentData() or "")
        pixmap = cached_pixmap(entry["asset"])
        if pixmap.isNull():
            QMessageBox.warning(self, APP_NAME, "找不到可以导出的图片，请重新选择素材。")
            return
        target, _ = QFileDialog.getSaveFileName(
            self, "导出 UU 静态屏保", str(Path.home() / "UU-privacy-screen.png"), "PNG (*.png)"
        )
        if not target:
            return
        if not target.lower().endswith(".png"):
            target += ".png"
        if IS_WINDOWS:
            canvas = QPixmap(2560, 1440)
            canvas.fill(QColor("black"))
            rect = image_rect(pixmap.width(), pixmap.height(), 2560, 1440, entry["fit"], False, (0, 0))
            with QPainter(canvas) as painter:
                painter.setRenderHint(QPainter.SmoothPixmapTransform)
                painter.drawPixmap(QRect(*rect), pixmap)
            pixmap = canvas
        output = QSaveFile(target)
        if not output.open(QSaveFile.OpenModeFlag.WriteOnly) or not pixmap.save(output, "PNG") or not output.commit():
            QMessageBox.warning(self, APP_NAME, "PNG 保存失败，请检查目标路径。")
            return
        self.footer_hint.setText("已导出 PNG")
        self.footer_hint.setVisible(True)
        self._notice_until = time.monotonic() + 3.0
        self.adjustSize()

    def set_fit(self, key):
        self._set_selection(fit=key)

    def set_enabled(self, enabled):
        if not self._update_config({**self.cfg, "enabled": bool(enabled)}):
            self.enable_box.blockSignals(True)
            self.enable_box.setChecked(self.cfg["enabled"])
            self.enable_box.blockSignals(False)
        self._refresh_status()

    def toggle_enabled(self):
        self.enable_box.setChecked(not self.enable_box.isChecked())

    def set_auto_start(self, enabled):
        if not apply_auto_start(bool(enabled)):
            self.autostart_box.blockSignals(True)
            self.autostart_box.setChecked(auto_start_enabled())
            self.autostart_box.blockSignals(False)
            QMessageBox.warning(self, APP_NAME, "设置开机启动失败，请检查系统权限。")
            return
        self._update_config({**self.cfg, "auto_start": bool(enabled)})

    def preview(self):
        monitor = self.monitor_selector.currentData()
        if monitor and not monitor_settings(self.cfg, monitor)["covered"]:
            QMessageBox.information(self, APP_NAME, "此显示器已设为不覆盖。")
            return
        if monitor and not self.drop_area.has_image():
            QMessageBox.information(self, APP_NAME, "请先给这块显示器设置图片。")
            return
        self.previewing = True
        self._apply_visibility()
        if not self.overlays.windows:
            self._exit_preview()
            QMessageBox.information(self, APP_NAME, "当前没有可预览的图片。")
        self._refresh_status()

    def _exit_preview(self):
        if self.previewing:
            self.previewing = False
            self._apply_visibility()
            self._refresh_status()

    def toggle_manual(self):
        self.manual_on = not self.manual_on
        self._apply_visibility()
        if self.manual_on and not self.overlays.windows and not self.previewing:
            self.manual_on = False
            self.overlays.hide_all()
        self._refresh_status()

    def _apply_visibility(self):
        if self.previewing:
            self.overlays.show_all(self.cfg, self.monitor_selector.currentData() or "", clickable=True)
        elif self.manual_on:
            self.overlays.show_all(self.cfg)
        else:
            self.overlays.hide_all()

    def _read_agent_status(self):
        """返回 (状态, 距上次更新的秒数)。瞬时读失败时沿用上一次结果，避免误报代理未运行。"""
        for attempt in (0, 1):
            try:
                status = read_json(self.status_path)
            except FileNotFoundError:
                self._last_status = {}
                return {}, None
            except (OSError, ValueError, TypeError):
                # 代理每两秒原子替换一次状态文件，面板刚好处在替换瞬间就会读失败。
                if not attempt:
                    continue
                age = time.time() - self._last_status.get("updated", 0)
                return (dict(self._last_status), age) if 0 <= age <= STATUS_GRACE else ({}, None)
            self._last_status = status
            return status, time.time() - status.get("updated", 0)
        return {}, None

    def _refresh_status(self):
        detail = ""
        state = None
        if self.previewing:
            style, label = "preview", "预览中"
        elif self.manual_on:
            style, label = "preview", "手动显示"
            if IS_WINDOWS:
                detail = "手动显示为普通置顶，无法保证遮住系统弹窗"
        elif IS_MACOS:
            style, label = "idle", "本机预览"
        else:
            status, age = self._read_agent_status()
            state = status.get("state")
            detail = status.get("detail", "")
            if state is None:
                if self._service_installed:
                    style, label = "paused", "未运行"
                    detail = "守护代理未运行"
                else:
                    style, label = "idle", "未安装"
            elif age is not None and age > STATUS_STALE:
                style, label = "paused", "无响应"
                detail = f"守护代理无响应（{int(age)} 秒）"
            elif state == "restoring":
                style, label = "paused", "恢复中"
            elif state == "error":
                style, label = "paused", "异常"
            elif state == "native":
                style, label = "paused", "原生屏保"
            elif state == "active":
                style, label = "active", "运行中"
            elif state == "paused":
                style, label = "paused", "已暂停"
            elif state == "waiting":
                style, label = "idle", "待机"
            elif self._service_installed:
                style, label = "paused", "未运行"
                detail = "守护代理未运行"
            else:
                style, label = "idle", "未安装"
        self.status_pill.set_state(style, label)
        ver = f"v{VERSION} · UU {self.uu_version}" if self.uu_version else f"v{VERSION}"
        media = getattr(self, "_media_meta", "")
        tip_lines = [part for part in (detail, media, ver) if part]
        self.status_pill.setToolTip("\n".join(tip_lines))
        show_notice = (
            style == "paused" and state not in ("paused", None) and bool(detail)
        ) or (style == "paused" and state is None and bool(detail)) or (
            self.manual_on and bool(detail)
        )
        if show_notice:
            self.footer_hint.setText(detail)
            if not self.footer_hint.isVisible():
                self.footer_hint.setVisible(True)
                self.adjustSize()
        elif time.monotonic() >= self._notice_until and self.footer_hint.isVisible():
            self.footer_hint.setVisible(False)
            self.adjustSize()

    # ------------------------------ 守护组件
    def _task_installed(self) -> bool:
        try:
            result = subprocess.run(
                ["schtasks", "/Query", "/TN", TASK_NAME],
                capture_output=True,
                text=True,
                errors="ignore",
                creationflags=0x08000000,
            )
            if result.returncode == 0:
                return True
            # 任务存在但当前用户无权查询时，schtasks 返回“拒绝访问”
            text = f"{result.stdout}\n{result.stderr}".lower()
            return "access is denied" in text or "拒绝访问" in text
        except Exception:  # noqa: BLE001
            return False

    def refresh_service_status(self) -> None:
        installed = self._task_installed()
        self._service_installed = installed
        if installed:
            self.service_label.setText("已安装")
            self.service_label.setToolTip("SYSTEM 权限守护服务运行中")
            self.service_btn.setText("卸载" if (RUNTIME_DIR / "version-3").exists() else "更新")
        else:
            self.service_label.setText("未安装")
            self.service_label.setToolTip("安装后可自动替换 UU 隐私屏保")
            self.service_btn.setText("安装")

    def toggle_service(self):
        current = (RUNTIME_DIR / "version-3").exists()
        if self._service_installed and not (RUNTIME_DIR / "version-2").exists():
            answer = QMessageBox.question(self, APP_NAME, "请先关闭旧版正在使用的 UU 隐私屏保。现在更新守护组件？")
            if answer != QMessageBox.Yes:
                return
        self._run_elevated(self._service_installed and current)

    def _run_elevated(self, uninstall):
        if not getattr(sys, "frozen", False):
            QMessageBox.information(self, APP_NAME, "请使用打包后的 exe 管理守护组件。")
            return
        script = MANAGE_TASK_SCRIPT.replace("__EXE__", str(Path(sys.executable)).replace("'", "''"))
        script = script.replace("__TASK__", TASK_NAME).replace("__UNINSTALL__", "$true" if uninstall else "$false")
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        args = f"-NoProfile -EncodedCommand {encoded}"
        shell_execute = ctypes.windll.shell32.ShellExecuteW
        shell_execute.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_int]
        shell_execute.restype = ctypes.c_ssize_t
        result = shell_execute(None, "runas", "powershell.exe", args, None, 1)
        if result <= 32:
            QMessageBox.warning(self, APP_NAME, f"无法启动管理员 PowerShell（代码 {result}）")
            return
        for delay in (3000, 8000, 16000):
            QTimer.singleShot(delay, self.refresh_service_status)

    # ------------------------------ 窗口 / 托盘
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not IS_WINDOWS:
            return
        try:
            hwnd = int(self.winId())
            value = ctypes.c_int(1)
            dwmapi = ctypes.windll.dwmapi
            for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE
                if dwmapi.DwmSetWindowAttribute(
                    wt.HWND(hwnd), attr, ctypes.byref(value), ctypes.sizeof(value)
                ) == 0:
                    break
            caption_color = ctypes.c_uint(0x00161414)  # DWMWA_CAPTION_COLOR -> #141416 (BGR)
            dwmapi.DwmSetWindowAttribute(wt.HWND(hwnd), 35, ctypes.byref(caption_color), ctypes.sizeof(caption_color))
        except Exception:  # noqa: BLE001
            pass

    def show_panel(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self) -> None:
        self.quitting = True
        self.overlays.hide_all()
        if getattr(self, "tray", None):
            self.tray.hide()
        QApplication.instance().quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.quitting or not getattr(self, "tray", None):
            self.overlays.hide_all()
            event.accept()
            QApplication.instance().quit()
            return
        event.ignore()
        self.hide()
        if IS_WINDOWS and not getattr(self, "_tray_notified", False):
            self._tray_notified = True
            self.tray.showMessage(
                APP_NAME,
                "已最小化到托盘，会在后台继续守护。",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )

    def nativeEvent(self, event_type, message):  # noqa: N802
        if not IS_WINDOWS:
            return super().nativeEvent(event_type, message)
        try:
            msg = wt.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.toggle_manual()
                return True, 0
        except Exception:  # noqa: BLE001
            pass
        return super().nativeEvent(event_type, message)


STYLE = """
* {
    font-family: "SF Pro Text", "SF Pro Display", "Segoe UI Variable Text", "Segoe UI", "PingFang SC", "Microsoft YaHei UI", sans-serif;
}
QWidget { background: transparent; color: rgba(255, 255, 255, 235); font-size: 13px; }
QWidget#MainWindow { background: #141416; }
QFrame#Card {
    background: #1E1E21;
    border: 1px solid rgba(255, 255, 255, 18);
    border-radius: 14px;
}
QFrame#Line { background: rgba(255, 255, 255, 14); border: none; margin: 0 16px; }
QFrame#FullLine { background: rgba(255, 255, 255, 14); border: none; }
QLabel#Title { font-size: 15px; font-weight: 600; color: rgba(255, 255, 255, 244); }
QLabel#RowName { font-size: 13px; font-weight: 500; color: rgba(255, 255, 255, 232); }
QLabel#Muted { font-size: 12px; color: rgba(235, 235, 245, 126); }
QLabel#Notice { font-size: 11px; color: #FFC15E; padding: 0 4px; }
QLabel#StatusPill {
    font-size: 11px; font-weight: 500;
    padding: 4px 11px 4px 22px;
    border-radius: 11px;
    background: rgba(255, 255, 255, 16);
    color: rgba(235, 235, 245, 195);
}
QLabel#StatusPill[state="active"] { background: rgba(48, 209, 88, 34); color: #79E696; }
QLabel#StatusPill[state="preview"] { background: rgba(10, 132, 255, 38); color: #75BCFF; }
QLabel#StatusPill[state="paused"] { background: rgba(255, 159, 10, 34); color: #FFC15E; }
QPushButton#Primary {
    background: #F5F5F7; color: #111113; border: none;
    border-radius: 7px; padding: 0 14px;
    font-size: 12px; font-weight: 600;
}
QPushButton#Primary:hover { background: #FFFFFF; }
QPushButton#Primary:pressed { background: #DCDCE0; }
QPushButton#Mini {
    background: rgba(255, 255, 255, 16); color: rgba(255, 255, 255, 228);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 7px; padding: 0 12px;
    font-size: 12px; font-weight: 500;
}
QPushButton#Mini:hover { background: rgba(255, 255, 255, 28); }
QPushButton#Mini:pressed { background: rgba(255, 255, 255, 12); }
QPushButton#Ghost {
    background: transparent; color: rgba(235, 235, 245, 172); border: none;
    border-radius: 6px; padding: 0 8px;
    font-size: 12px; font-weight: 500;
}
QPushButton#Ghost:hover { background: rgba(255, 255, 255, 16); color: #FFFFFF; }
QPushButton#Ghost:disabled { color: rgba(235, 235, 245, 62); background: transparent; }
QComboBox#InlineCombo {
    background: transparent; border: none;
    padding: 0 22px 0 2px;
    font-size: 12px; font-weight: 500;
    color: rgba(255, 255, 255, 228);
}
QComboBox#InlineCombo:hover { color: #FFFFFF; }
QComboBox#InlineCombo:disabled { color: rgba(255, 255, 255, 210); }
QComboBox#InlineCombo::drop-down { width: 20px; border: none; background: transparent; }
QComboBox#InlineCombo::down-arrow { image: none; width: 0; height: 0; }
QComboBox QAbstractItemView {
    background: #2C2C2E;
    color: rgba(255, 255, 255, 235);
    border: 1px solid #3A3A3F;
    border-radius: 0px;
    padding: 4px;
    outline: none;
    selection-background-color: #0A84FF;
    selection-color: #FFFFFF;
}
QComboBox QAbstractItemView::item { padding: 6px 10px; border-radius: 5px; }
QSpinBox {
    background: rgba(255, 255, 255, 16);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 6px;
    padding: 0 18px 0 6px;
    font-size: 12px;
}
QSpinBox:focus { border-color: rgba(255, 255, 255, 76); }
QSpinBox::up-button, QSpinBox::down-button { width: 16px; border: none; background: transparent; }
QSpinBox::up-arrow, QSpinBox::down-arrow { image: none; width: 0; height: 0; }
QMenu {
    background: #2C2C2E;
    border: 1px solid rgba(255, 255, 255, 32);
    border-radius: 10px; padding: 5px;
}
QMenu::item { padding: 6px 20px; border-radius: 5px; color: rgba(255, 255, 255, 230); font-size: 12px; }
QMenu::item:selected { background: #0A84FF; color: #FFFFFF; }
QToolTip {
    background: #2C2C2E; color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 32);
    border-radius: 6px; padding: 4px 8px; font-size: 11px;
}
QMessageBox { background: #262628; color: rgba(255, 255, 255, 235); }
QMessageBox QPushButton {
    background: #F5F5F7; color: #111113; border: none; border-radius: 6px;
    padding: 5px 16px; font-size: 12px; font-weight: 600;
}
"""


# ---------------------------------------------------------------- 测试窗口
def run_fake_privacy_window(seconds: int = 20) -> int:
    """创建只能被测试代理识别的窗口。"""
    global _FAKE_WNDPROC
    app = QApplication.instance() or QApplication([])
    _FAKE_WNDPROC = WNDPROC(
        lambda hwnd, msg, wp, lp: user32.DefWindowProcW(hwnd, msg, wp, lp)
    )
    wc = WNDCLASSW()
    wc.lpfnWndProc = _FAKE_WNDPROC
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.lpszClassName = TEST_WINDOW_CLASS
    wc.hbrBackground = ctypes.c_void_p(6)  # BLACK_BRUSH
    user32.RegisterClassW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(
        ctypes.c_ulong(0x00000008),  # WS_EX_TOPMOST
        TEST_WINDOW_CLASS,
        "UU 屏保测试窗口",
        ctypes.c_ulong(0x80000000),  # WS_POPUP
        80,
        80,
        900,
        600,
        None,
        None,
        wc.hInstance,
        None,
    )
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    user32.ShowWindow(wt.HWND(hwnd), 5)
    # 模拟 UU 反复把自己的窗口抬到最前，用于验证覆盖层层级
    reassert = QTimer()
    reassert.setInterval(50)
    reassert.timeout.connect(lambda: raise_topmost(int(hwnd)))
    reassert.start()
    QTimer.singleShot(seconds * 1000, app.quit)
    print(f"已创建测试隐私屏保窗口，{seconds} 秒后自动关闭。按 Ctrl+C 退出。")
    try:
        return app.exec()
    except KeyboardInterrupt:
        return 0


# ---------------------------------------------------------------- 入口
def main() -> int:
    if not (IS_WINDOWS or IS_MACOS):
        raise SystemExit("This app supports Windows and macOS.")
    if IS_MACOS and any(arg in sys.argv for arg in ("--agent", "--launcher", "--test-window")):
        raise SystemExit("These modes require the Windows guard.")
    setup_logging()

    argv = sys.argv[1:]
    silent = "--silent" in argv

    if IS_WINDOWS and "--test-window" in argv:
        seconds = 20
        for i, arg in enumerate(argv):
            if arg == "--seconds" and i + 1 < len(argv):
                try:
                    seconds = int(argv[i + 1])
                except ValueError:
                    pass
        return run_fake_privacy_window(seconds)

    if IS_WINDOWS:
        kernel32.CreateMutexW(None, False, f"{APP_ID}_SingleInstance")
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            return 0

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(make_app_icon())

    cfg = load_config()

    overlays = OverlayManager()
    window = MainWindow(cfg, overlays)
    window.setObjectName("MainWindow")
    if not silent:
        window.show()

    if IS_WINDOWS:
        # 全局快捷键 Ctrl+Alt+S：手动显示 / 隐藏
        hwnd = int(window.winId())
        if user32.RegisterHotKey(
            wt.HWND(hwnd), HOTKEY_ID, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_S
        ):
            log.info("已注册快捷键 Ctrl+Alt+S")
        else:
            log.warning("快捷键注册失败")

    log.info("启动完成 silent=%s", silent)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
