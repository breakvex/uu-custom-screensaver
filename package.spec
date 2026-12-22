# -*- mode: python; coding: utf-8 -*-

from pathlib import PureWindowsPath
import os
import re
import sys

analysis = Analysis(['app.py'], excludes=['PySide6.QtNetwork'])
binary_names = {PureWindowsPath(entry[0]).name.lower() for entry in analysis.binaries}

qt_plugins = {
    'platforms/qwindows.dll', 'platforms/qoffscreen.dll',
    'imageformats/qgif.dll', 'imageformats/qico.dll', 'imageformats/qjpeg.dll',
    'imageformats/qwebp.dll', 'styles/qmodernwindowsstyle.dll', 'styles/qwindowsvistastyle.dll',
}


def keep_file(entry):
    relative = PureWindowsPath(entry[0])
    path, filename = relative.as_posix().lower(), relative.name.lower()
    prefix = 'pyside6/plugins/'
    if path.startswith(prefix):
        return path.removeprefix(prefix) in qt_plugins
    if path.startswith('pyside6/translations/'):
        return path.endswith(('_en.qm', '_zh_cn.qm', '_zh_tw.qm'))
    if filename == 'opengl32sw.dll':
        return False  # The panel and previews use raster QWidget painting.
    if filename in {'icu.dll', 'icuuc.dll', 'icuin.dll'}:
        return False  # Keep the Windows ICU ABI even when Conda shadows it on PATH.
    icu_data = re.fullmatch(r'icudt(\d+)\.dll', filename)
    if icu_data and f'icuuc{icu_data.group(1)}.dll' not in binary_names:
        return False
    return filename not in {'qt6pdf.dll', 'qt6svg.dll'}


analysis.binaries = [entry for entry in analysis.binaries if keep_file(entry)]
analysis.datas = [entry for entry in analysis.datas if keep_file(entry)]


def runtime_libraries():
    """conda 版 Python 的扩展模块依赖 Library\\bin 里的运行库，PyInstaller 的搜索路径里没有这些文件。

    缺 ffi.dll 会让 `import ctypes` 直接失败（窗口里显示 "DLL load failed while importing
    _ctypes"），缺 libcrypto 会让 hashlib 失败，所以按名字显式补进包里。
    """
    wanted = (
        "ffi.dll", "libcrypto-3-x64.dll", "libssl-3-x64.dll", "liblzma.dll",
        "libmpdec-4.dll", "libbz2.dll", "zstd.dll",
        # PySide6 6.12 的 Qt6Core.dll 直接依赖 icuuc.dll，wheel 里没有带，
        # 只有 conda 的 Library\bin 才有，缺了就会报“no Qt platform plugin could be initialized”。
        "icuuc.dll", "icudt78.dll",
    )
    roots = []
    for base in {sys.base_prefix, sys.prefix}:
        roots += [os.path.join(base, "Library", "bin"), os.path.join(base, "DLLs"), base]
    found = []
    for name in wanted:
        for root in roots:
            path = os.path.join(root, name)
            if os.path.isfile(path):
                found.append((name, path, "BINARY"))
                break
    return found


analysis.binaries += runtime_libraries()

exe = EXE(
    PYZ(analysis.pure), analysis.scripts, analysis.binaries, analysis.datas,
    name='UU自定义屏保', console=False, upx=False, icon='assets/icon.ico',
)
