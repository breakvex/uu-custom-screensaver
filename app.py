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

    from agent import RUNTIME_DIR, TEST_WINDOW_CLASS, current_session, get_monitors

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSaveFile, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QGuiApplication,
    QIcon,
    QImage,
    QImageReader,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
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
VERSION = "1.3.0"

_data_override = os.environ.get("UU_SCREENSAVER_DATA_DIR")
CONFIG_DIR = Path(_data_override) if _data_override else (
    Path.home() / "Library" / "Application Support" / APP_ID if IS_MACOS else SHARED_DIR
)
CONFIG_PATH = CONFIG_DIR / "config.json"
LOG_PATH = CONFIG_DIR / "app.log"
LEGACY_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_ID
TASK_NAME = "UU自定义屏保守护"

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
    for name in ("ProgramFiles", "ProgramFiles(x86)"):
        if name not in os.environ:
            continue
        executable = Path(os.environ[name]) / "Netease" / "GameViewer" / "bin" / "GameViewer.exe"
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
class ImageDropArea(QFrame):
    clicked = Signal()
    filesDropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropArea")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(300, 170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._pixmap = QPixmap()
        self._hover = False
        self._file_name = ""

    def set_image(self, pixmap, name):
        self._pixmap = pixmap
        self._file_name = name
        self.update()

    def has_image(self) -> bool:
        return not self._pixmap.isNull()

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
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls()
                 if url.toLocalFile().lower().endswith(IMAGE_SUFFIXES)]
        if paths:
            self.filesDropped.emit(paths)
            event.acceptProposedAction()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        painter.setClipPath(path)
        painter.fillRect(rect, QColor("#101218"))

        if not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                rect.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            x = rect.x() + (rect.width() - scaled.width()) // 2
            y = rect.y() + (rect.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
            # 底部渐变条 + 文件名
            grad = QPainterPath()
            grad.addRect(rect.x(), rect.bottom() - 42, rect.width(), 42)
            painter.fillPath(grad, QColor(0, 0, 0, 150))
            painter.setPen(QColor("#FFFFFF"))
            font = painter.font()
            font.setPointSize(9)
            painter.setFont(font)
            painter.drawText(
                QRect(rect.x() + 12, rect.bottom() - 34, rect.width() - 24, 26),
                Qt.AlignVCenter | Qt.AlignLeft,
                self._file_name,
            )
        else:
            pen = QPen(QColor("#3A4150"))
            pen.setWidth(1)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 13, 13)
            painter.setPen(QColor("#FF6B9D" if self._hover else "#9AA3B2"))
            font = painter.font()
            font.setPointSize(11)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                rect.adjusted(0, -18, 0, -18), Qt.AlignCenter, "点击选择屏保图片"
            )
            font.setPointSize(8)
            font.setBold(False)
            painter.setFont(font)
            painter.setPen(QColor("#6B7484"))
            painter.drawText(
                rect.adjusted(0, 18, 0, 18),
                Qt.AlignCenter,
                "支持 JPG / PNG / WEBP，也可以直接拖进来",
            )
        painter.end()


class ToggleSwitch(QAbstractButton):
    """自绘开关，避免原生 checkbox 的样式限制。"""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(30)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(240, 30)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        track = QRect(0, (self.height() - 24) // 2, 44, 24)
        painter.setBrush(QColor("#FF6B9D") if self.isChecked() else QColor("#2A3042"))
        painter.drawRoundedRect(track, 12, 12)
        knob_r = 8
        cx = track.right() - 12 if self.isChecked() else track.left() + 12
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QPoint(int(cx), track.center().y()), knob_r, knob_r)
        painter.setPen(QColor("#D8DDEA"))
        painter.setFont(self.font())
        painter.drawText(
            QRect(56, 0, self.width() - 56, self.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            self.text(),
        )
        painter.end()


class SectionCard(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")


class StatusPill(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("StatusPill")
        self.set_state("idle", "等待隐私屏保…")

    def set_state(self, state: str, text: str) -> None:
        self.setProperty("state", state)
        self.setText("● " + text)
        self.style().unpolish(self)
        self.style().polish(self)


def make_app_icon(size: int = 256) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor("#FF6B9D"))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(QRect(8, 8, size - 16, size - 16), size * 0.28, size * 0.28)
    painter.setBrush(QColor("#FFFFFF"))
    # 简化的“山与太阳”图形
    path = QPainterPath()
    path.moveTo(size * 0.16, size * 0.72)
    path.lineTo(size * 0.42, size * 0.40)
    path.lineTo(size * 0.58, size * 0.58)
    path.lineTo(size * 0.70, size * 0.44)
    path.lineTo(size * 0.86, size * 0.72)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawEllipse(QPoint(int(size * 0.72), int(size * 0.30)), size * 0.08, size * 0.08)
    painter.end()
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

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_app_icon())
        avail = QGuiApplication.primaryScreen().availableGeometry()
        width = max(660, min(780, avail.width() - 80))
        height = max(540, min(620, avail.height() - 80))
        self.setMinimumSize(660, 540)
        self.resize(width, height)
        self.setStyleSheet(STYLE)
        self.move(
            avail.x() + (avail.width() - width) // 2,
            avail.y() + (avail.height() - height) // 2,
        )

        self._build_ui()
        self._load_into_ui()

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
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(16)

        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(make_app_icon(44).pixmap(44, 44))
        logo.setFixedSize(44, 44)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("UU 自定义屏保")
        title.setObjectName("Title")
        subtitle = QLabel("把 UU远程 的隐私屏保，换成你喜欢的图片")
        subtitle.setObjectName("Subtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addWidget(logo)
        header.addSpacing(10)
        header.addLayout(title_box)
        header.addStretch(1)
        self.status_pill = StatusPill()
        header.addWidget(self.status_pill, 0, Qt.AlignTop)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(16)

        left = SectionCard()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 16, 16, 16)
        left_layout.setSpacing(12)
        left_title = QLabel("屏保图片")
        left_title.setObjectName("CardTitle")
        left_layout.addWidget(left_title)
        selector_row = QHBoxLayout()
        self.monitor_selector = QComboBox()
        self.monitor_selector.setAccessibleName("选择显示器")
        self.monitor_selector.currentIndexChanged.connect(self._load_image_selection)
        selector_row.addWidget(self.monitor_selector, 1)
        self.reset_monitor_btn = QPushButton("使用默认")
        self.reset_monitor_btn.clicked.connect(self.reset_monitor)
        selector_row.addWidget(self.reset_monitor_btn)
        left_layout.addLayout(selector_row)
        self.drop_area = ImageDropArea()
        self.drop_area.clicked.connect(self.choose_image)
        self.drop_area.filesDropped.connect(self.set_images)
        left_layout.addWidget(self.drop_area)
        self.image_hint = QLabel("建议使用 1920×1080 以上的横图，显示效果最佳")
        self.image_hint.setObjectName("Hint")
        left_layout.addWidget(self.image_hint)
        self.cover_box = QCheckBox("屏保开启时覆盖此屏" if IS_WINDOWS else "预览时覆盖此屏")
        self.cover_box.toggled.connect(lambda covered: self._set_selection(covered=covered))
        left_layout.addWidget(self.cover_box)
        body.addWidget(left, 3)

        right_box = QVBoxLayout()
        right_box.setSpacing(16)

        fit_card = SectionCard()
        fit_layout = QVBoxLayout(fit_card)
        fit_layout.setContentsMargins(16, 14, 16, 16)
        fit_layout.setSpacing(10)
        fit_title = QLabel("显示方式")
        fit_title.setObjectName("CardTitle")
        fit_layout.addWidget(fit_title)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(8)
        self.fit_group = QButtonGroup(self)
        self.fit_group.setExclusive(True)
        self.fit_buttons = {}
        for key, label in (
            ("cover", "填满裁切"),
            ("contain", "完整显示"),
            ("stretch", "拉伸铺满"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("Seg")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self.fit_group.addButton(btn)
            self.fit_buttons[key] = btn
            seg_row.addWidget(btn)
            btn.clicked.connect(lambda _c=False, k=key: self.set_fit(k))
        fit_layout.addLayout(seg_row)
        self.shift_box = QCheckBox("OLED 像素位移")
        self.shift_box.setToolTip("每分钟把画面移动约 2 个物理像素")
        self.shift_box.toggled.connect(lambda shift: self._set_selection(shift=shift))
        fit_layout.addWidget(self.shift_box)
        self.interval_row = QWidget()
        interval_layout = QHBoxLayout(self.interval_row)
        interval_layout.setContentsMargins(0, 0, 0, 0)
        interval_label = QLabel("幻灯片间隔")
        self.slide_interval = QSpinBox()
        self.slide_interval.setRange(1, 300)
        self.slide_interval.setSuffix(" 秒")
        self.slide_interval.setKeyboardTracking(False)
        self.slide_interval.valueChanged.connect(lambda interval: self._set_selection(interval=interval))
        interval_label.setBuddy(self.slide_interval)
        interval_layout.addWidget(interval_label, 1)
        interval_layout.addWidget(self.slide_interval)
        fit_layout.addWidget(self.interval_row)
        right_box.addWidget(fit_card)

        if IS_WINDOWS:
            switch_card = SectionCard()
            switch_layout = QVBoxLayout(switch_card)
            switch_layout.setContentsMargins(16, 14, 16, 14)
            switch_layout.setSpacing(12)

            self.enable_box = ToggleSwitch("自动替换隐私屏保")
            self.enable_box.toggled.connect(self.set_enabled)
            switch_layout.addWidget(self.enable_box)

            self.autostart_box = ToggleSwitch("开机自动启动")
            self.autostart_box.toggled.connect(self.set_auto_start)
            switch_layout.addWidget(self.autostart_box)

            service_row = QHBoxLayout()
            service_row.setSpacing(8)
            self.service_label = QLabel("守护组件：检查中…")
            self.service_label.setObjectName("Hint")
            service_row.addWidget(self.service_label)
            service_row.addStretch(1)
            self.service_btn = QPushButton("安装")
            self.service_btn.setObjectName("Mini")
            self.service_btn.setCursor(Qt.PointingHandCursor)
            self.service_btn.clicked.connect(self.toggle_service)
            service_row.addWidget(self.service_btn)
            switch_layout.addLayout(service_row)
            right_box.addWidget(switch_card)

        tip_card = SectionCard()
        tip_layout = QVBoxLayout(tip_card)
        tip_layout.setContentsMargins(16, 14, 16, 14)
        tip_layout.setSpacing(6)
        tip_title = QLabel("使用小贴士")
        tip_title.setObjectName("CardTitle")
        tip_layout.addWidget(tip_title)
        tip = QLabel(
            "在被控端安装守护组件。\n"
            "选择一块显示器可以单独选图和预览。\n"
            "Ctrl+Alt+S 手动显示或隐藏。"
            if IS_WINDOWS else
            "本机预览可能出现在录屏或远控画面中。\n"
            "导出静态图片后，可在 UU 隐私屏保中上传。"
        )
        tip.setObjectName("Hint")
        tip.setWordWrap(True)
        tip_layout.addWidget(tip)
        right_box.addWidget(tip_card)
        right_box.addStretch(1)

        body.addLayout(right_box, 2)
        root.addLayout(body, 1)

        footer = QHBoxLayout()
        self.footer_hint = QLabel("")
        self.footer_hint.setObjectName("Hint")
        self.footer_hint.setWordWrap(True)
        footer.addWidget(self.footer_hint, 1)
        self.black_btn = QPushButton("纯黑背景")
        self.black_btn.setObjectName("Secondary")
        self.black_btn.setCursor(Qt.PointingHandCursor)
        self.black_btn.setToolTip("一键使用纯黑图片，不需要自己找图")
        self.black_btn.clicked.connect(self.use_black_preset)
        self.preview_btn = QPushButton("预览")
        self.preview_btn.setObjectName("Secondary")
        self.preview_btn.setCursor(Qt.PointingHandCursor)
        self.preview_btn.clicked.connect(self.preview)
        self.pick_btn = QPushButton("选择图片 / GIF")
        self.pick_btn.setObjectName("Primary")
        self.pick_btn.setCursor(Qt.PointingHandCursor)
        self.pick_btn.clicked.connect(self.choose_image)
        if IS_MACOS:
            self.export_btn = QPushButton("导出 UU 图片")
            self.export_btn.setObjectName("Secondary")
            self.export_btn.setToolTip("将当前配置的首帧保存为 PNG")
            self.export_btn.clicked.connect(self.export_uu_image)
            footer.addWidget(self.export_btn)
        footer.addWidget(self.black_btn)
        footer.addWidget(self.preview_btn)
        footer.addWidget(self.pick_btn)
        root.addLayout(footer)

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
            self.refresh_service_status()
        self._refresh_status()

    def _load_monitors(self, _screen=None):
        selected = self.monitor_selector.currentData()
        entries = []
        if IS_WINDOWS:
            try:
                for monitor in get_monitors():
                    left, top, right, bottom = monitor.rect
                    name = monitor.name.rsplit("\\", 1)[-1]
                    entries.append((f"{name}  {right - left} × {bottom - top}", monitor.name))
            except RuntimeError:
                pass
        else:
            for screen, key, label in qt_display_ids(QGuiApplication.screens()):
                dpr = screen.devicePixelRatio()
                size = screen.size()
                entries.append((f"{label}  {round(size.width() * dpr)} × {round(size.height() * dpr)}", key))
        self.monitor_selector.blockSignals(True)
        self.monitor_selector.clear()
        self.monitor_selector.addItem("默认 · 所有未单独设置的屏幕", "")
        for label, key in entries:
            self.monitor_selector.addItem(label, key)
        self.monitor_selector.setCurrentIndex(max(0, self.monitor_selector.findData(selected)))
        self.monitor_selector.blockSignals(False)
        self._load_image_selection()

    def _load_image_selection(self, _index=None):
        monitor = self.monitor_selector.currentData() or ""
        override = self.cfg["monitors"].get(monitor)
        entry = override or self.cfg
        self.drop_area.set_image(cached_pixmap(entry["asset"]), entry["image"])
        self.fit_buttons[entry["fit"]].setChecked(True)
        self.reset_monitor_btn.setEnabled(bool(override))
        self.cover_box.setVisible(bool(monitor))
        for widget, setter, value in (
            (self.cover_box, self.cover_box.setChecked, entry["covered"]),
            (self.shift_box, self.shift_box.setChecked, entry["shift"]),
            (self.slide_interval, self.slide_interval.setValue, entry["interval"]),
        ):
            widget.blockSignals(True)
            setter(value)
            widget.blockSignals(False)
        self.interval_row.setVisible(entry["source"] == "slideshow")
        if IS_MACOS:
            self.export_btn.setEnabled(self.drop_area.has_image())
        if not entry["covered"]:
            hint = "其他屏幕替换时，现场可以看到此屏桌面" if IS_WINDOWS else "预览会跳过此屏"
        elif entry["source"] == "gif":
            hint = f"GIF · {len(entry['frames'])} 帧"
        elif entry["source"] == "slideshow":
            hint = f"幻灯片 · {len(entry['frames'])} 张"
        else:
            hint = "可以拖入 GIF，或同时选择多张图片"
        self.image_hint.setText(hint)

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
        output = QSaveFile(target)
        if not output.open(QSaveFile.OpenModeFlag.WriteOnly) or not pixmap.save(output, "PNG") or not output.commit():
            QMessageBox.warning(self, APP_NAME, "PNG 保存失败，请检查目标路径。")
            return
        self.footer_hint.setText("PNG 已导出，可在 UU 隐私屏保中上传")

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

    def _refresh_status(self):
        detail = ""
        if self.previewing:
            style, label = "preview", "预览中（点击屏幕退出）"
        elif self.manual_on:
            style, label = "preview", "手动显示中"
        elif IS_MACOS:
            style, label = "idle", "本机预览"
        else:
            try:
                status = read_json(self.status_path)
                if time.time() - status.get("updated", 0) > 7:
                    status = {}
            except (OSError, ValueError, TypeError):
                status = {}
            state = status.get("state")
            detail = status.get("detail", "")
            if state == "restoring":
                style, label = "paused", "正在恢复 UU 屏保"
            elif state == "error":
                style, label = "paused", "替换失败"
            elif state == "active":
                style, label = "active", "已替换隐私屏保"
            elif state == "paused":
                style, label = "paused", "已暂停"
            elif state == "waiting":
                style, label = "idle", "等待 UU 隐私屏保"
            elif self._service_installed:
                style, label = "paused", "守护代理未运行"
            else:
                style, label = "idle", "等待安装守护组件"
        self.status_pill.set_state(style, label)
        self.footer_hint.setText(detail or (f"UU 远程 {self.uu_version}" if self.uu_version else " "))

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
            self.service_label.setText("守护组件：已安装（SYSTEM 权限）")
            self.service_btn.setText("卸载" if (RUNTIME_DIR / "version-3").exists() else "更新")
        else:
            self.service_label.setText("守护组件：未安装，无法覆盖 UU 自带屏保")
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
* { font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; }
QWidget { background: transparent; color: #E9ECF2; font-size: 13px; }
QWidget#MainWindow { background: #0E1015; }
QFrame#Card {
    background: #161922;
    border: 1px solid #232837;
    border-radius: 16px;
}
QLabel#Title { font-size: 20px; font-weight: 700; color: #FFFFFF; }
QLabel#Subtitle { font-size: 12px; color: #8C94A6; }
QLabel#CardTitle { font-size: 13px; font-weight: 700; color: #D8DDEA; }
QLabel#Hint { font-size: 11px; color: #7A8296; line-height: 1.6em; }
QFrame#DropArea { border-radius: 14px; }
QLabel#StatusPill {
    font-size: 11px;
    padding: 5px 12px;
    border-radius: 11px;
    background: #1D2130;
    color: #98A1B4;
}
QLabel#StatusPill[state="active"] { background: rgba(76, 217, 100, 0.12); color: #4CD964; }
QLabel#StatusPill[state="preview"] { background: rgba(255, 107, 157, 0.14); color: #FF7EA8; }
QLabel#StatusPill[state="paused"] { background: rgba(255, 159, 67, 0.12); color: #FFA94D; }
QPushButton#Primary {
    background: #FF6B9D; color: #FFFFFF; border: none; border-radius: 10px;
    padding: 9px 22px; font-weight: 700; font-size: 13px;
}
QPushButton#Primary:hover { background: #FF85AF; }
QPushButton#Primary:pressed { background: #E85B8D; }
QPushButton#Secondary {
    background: #1D2130; color: #E9ECF2; border: 1px solid #2C3245;
    border-radius: 10px; padding: 9px 18px; font-size: 13px;
}
QPushButton#Secondary:hover { background: #242A3B; border-color: #3A4257; }
QPushButton#Seg {
    background: #1D2130; color: #98A1B4; border: 1px solid #2A3042;
    border-radius: 9px; padding: 7px 0; font-size: 12px;
}
QPushButton#Seg:hover { color: #D8DDEA; }
QPushButton#Seg:checked {
    background: rgba(255, 107, 157, 0.16); color: #FF7EA8;
    border: 1px solid rgba(255, 107, 157, 0.55); font-weight: 700;
}
QPushButton#Mini {
    background: #232837; color: #E9ECF2; border: 1px solid #2C3245;
    border-radius: 8px; padding: 4px 12px; font-size: 11px;
}
QPushButton#Mini:hover { background: #2C3245; border-color: #3A4257; }
QMenu {
    background: #1A1E29; border: 1px solid #2A3042; border-radius: 10px; padding: 6px;
}
QMenu::item { padding: 7px 22px; border-radius: 6px; color: #D8DDEA; }
QMenu::item:selected { background: #262C3D; }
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
