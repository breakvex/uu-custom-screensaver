# -*- mode: python; coding: utf-8 -*-
"""目录版打包（onedir）。

单文件版需要把内容解包到 %TEMP%\_MEIxxxx，这台机器上 PyInstaller 的 bootloader
创建临时目录会失败（"Could not create temporary directory!"），目录版不依赖临时解包。
"""

from pathlib import PureWindowsPath
import os
import re
import sys

analysis = Analysis(['app.py'], excludes=['PySide6.QtNetwork'])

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
        return False
    if filename in {'icu.dll', 'icuuc.dll', 'icuin.dll'}:
        return False
    icu_data = re.fullmatch(r'icudt(\d+)\.dll', filename)
    if icu_data and f'icuuc{icu_data.group(1)}.dll' not in {PureWindowsPath(e[0]).name.lower() for e in analysis.binaries}:
        return False
    return filename not in {'qt6pdf.dll', 'qt6svg.dll'}


analysis.binaries = [entry for entry in analysis.binaries if keep_file(entry)]
analysis.datas = [entry for entry in analysis.datas if keep_file(entry)]


def runtime_libraries():
    wanted = (
        'ffi.dll', 'libcrypto-3-x64.dll', 'libssl-3-x64.dll', 'liblzma.dll',
        'libmpdec-4.dll', 'libbz2.dll', 'zstd.dll',
        'icuuc.dll', 'icudt78.dll',
    )
    roots = []
    for base in {sys.base_prefix, sys.prefix}:
        roots += [os.path.join(base, 'Library', 'bin'), os.path.join(base, 'DLLs'), base]
    found = []
    for name in wanted:
        for root in roots:
            path = os.path.join(root, name)
            if os.path.isfile(path):
                found.append((name, path, 'BINARY'))
                break
    return found


analysis.binaries += runtime_libraries()

exe = EXE(
    PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True,
    name='UU自定义屏保', console=False, upx=False, icon='assets/icon.ico',
)
coll = COLLECT(exe, analysis.binaries, analysis.datas, name='UU自定义屏保')
