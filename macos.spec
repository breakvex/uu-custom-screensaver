# -*- mode: python; coding: utf-8 -*-

analysis = Analysis(['app.py'], excludes=['agent', 'winreg'])

exe = EXE(
    PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True,
    name='UUCustomScreensaver', console=False, upx=False,
)

distribution = COLLECT(exe, analysis.binaries, analysis.datas, name='UUCustomScreensaver', upx=False)

app = BUNDLE(
    distribution,
    name='UUCustomScreensaver.app',
    icon='assets/icon.ico',
    bundle_identifier='app.uucustomscreensaver.preview',
    info_plist={'CFBundleDisplayName': 'UU 自定义屏保', 'NSHighResolutionCapable': True},
)
