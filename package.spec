# -*- mode: python; coding: utf-8 -*-

from pathlib import PureWindowsPath
import re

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

exe = EXE(
    PYZ(analysis.pure), analysis.scripts, analysis.binaries, analysis.datas,
    name='UU自定义屏保', console=False, upx=False, icon='assets/icon.ico',
)
