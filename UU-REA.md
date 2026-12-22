# UU 4.49.0.6162 隐私屏保窗口分析

本机 Windows 11 26200，REA 6.4.0。当前 rc2 能复现普通建窗路径和样式。实机测试仍为 Band 1，未达到 UU 原生窗口的 Band 2。

## 证据与边界

1. 使用本地 `D:\projects\rea\rea.cmd inspect-pe-resources` 分析 GameViewer、GameViewerLauncher、GameViewerService、GameViewerServer。原始 JSON 保存在 `build/rea-uu/`。GameViewerServer 的 SHA-256 是 `676f28fa7cbd8b2b916e05ae03b1d1cff91bab23a14ab172c37225a79b51ea7d`，其内嵌清单为 316 字节，声明 DPI 感知，没有声明 uiAccess。其余三个组件的清单显式写明 false。
2. REA 的资源分析只证明样本身份及资源内容。另用 pefile 核对该样本的 PE 导入表、x64 指令引用和函数范围。隐私窗口类名和标题在同一函数中传入 CreateWindowExW。注册使用 RegisterClassExW，建窗使用 WS_POPUP。实测时的扩展样式 0x0A0800A8 与该函数中的一个分支相符。它比旧版 0x080800A8 多一个 WS_EX_COMPOSITED。此分支包含 ShowWindow 和 SetLayeredWindowAttributes 的调用。该组件另有 SetWindowDisplayAffinity(0x11) 调用，未验证每个隐私窗口都经过这条路径。
3. 二进制包含 UIAccess 检查相关文字。未见直接导入 CreateWindowInBand，也未找到其明文名称。单靠这两点不能推出完整的启动方式、排除动态分派或证明是何种授权方式。
4. 之前在本机读取到 UU 隐私窗口为 Band 2。在一次悬停时，预览中心命中 explorer.exe 的 XamlExplorerHostIslandWindow，Band 7。周围桌面和任务栏为 Band 1。未确认具体应用，命中测试不单独证明像素的合成来源。Band 数字不是数值优先级。
5. 1.4.0-rc1 在已安装代理中记录了 Band 2 创建失败，错误 5。rc2 改用 CreateWindowExW 并校验结果。建窗权限由 Windows 决定，未更改系统策略或 UU 文件。

## 验证

在项目根目录运行 `.\.venv\Scripts\python.exe tools\verify_overlay_evidence.py`。脚本核验本机 REA 记录与清单哈希，并将两种样式各建一个 4×4 的屏外窗口。两个窗口在显示前后均为 Band 1，捕获排除与分层属性设置均成功。

rc2 打包程序在隔离测试目录启动。系统读回 Band 1 后，报告 native，模拟隐私窗口保持原位，没有生成迁移记录。2560×1440 PNG 导出通过全像素纯黑校验。现有 1.4.0-rc1 安装未被替换。

## 仍待验证

要证明完整目标，需要自定义窗口在真实控制台中通过层级、鼠标穿透与捕获排除校验，现场屏仍纯黑，远程端可悬停、点击、右键，并能正常结束隐私模式。单元测试或普通窗口样式不足以证明这些效果。

## 本机权限核对

重新查询发现 GameViewerServer 进程存在，当前代理在等待隐私窗口。读取服务器进程的 UIAccess 状态时 Windows 返回错误 5，未获得该标志的值。不能据此判定它为 false。当前普通测试进程的该标志为 false。现场复测应分别记录原生和自定义窗口的实际层级。

## rc3 绘图兼容性

实测 rc2 的 WS_EX_COMPOSITED 与原 UpdateLayeredWindow 绘制组合返回错误 87。此前的 Band 检查在首次绘制前就退出，早期测试未能暴露这一缺陷。rc3 使用 SetLayeredWindowAttributes、全不透明度和 WM_PAINT 重绘，不设透明色以保留用户图像的绿色像素。屏幕外对照测试显示普通建窗、显示、20 次重新置顶后均为 Band 1。

运行 .venv\Scripts\python.exe tools\test_offscreen_paint.py 可执行 GDI 集成验证。它将测试期望值设为当前进程实际可用的层级，仅验证绘制和资源释放。100 帧屏幕外测试通过，GDI 计数从 0 到 2 再回到 0。发行程序仍要求 Band 2。打包后隔离测试保留模拟原生窗口，未产生移动记录。尚未验证 Band 2 运行效果。

## rc4 TokenUIAccess 补充核验与改动

1. 进一步静态核验本机 `GameViewerService.exe`（`rva 0x1713c0`–`0x171997`）、`GameViewerServer.exe`（`rva 0xe0b5c5`–`0xe0b8f4`）等组件：均内置同一段 `winlogon_token` helper，打开目标会话 `winlogon.exe`、复制为主令牌（`TOKEN_ALL_ACCESS`），依次调用 `SetTokenInformation(..., 0x0C /* TokenSessionId */, &sessionId, 4)` 与 `SetTokenInformation(..., 0x1A /* TokenUIAccess */, &1, 4)`。`GameViewerServer.exe` 的 `checkForUIAccess`（`rva 0x4fcb65`）通过 `GetTokenInformation(..., 0x1A, ...)` 校验自身 `TokenUIAccess`。
2. `private_screen_window.cpp`（`rva 0x6a215f`）仅调用 `user32!CreateWindowExW`，`window_capture_exclusion.cpp`（`rva 0x6ab1c6`）除 `SetWindowDisplayAffinity(0x11)` 外还调用 `DwmSetWindowAttribute(hwnd, 12 /* DWMWA_EXCLUDED_FROM_PEEK */, &1, 4)`。该文件范围的 `LoadLibraryW` + 3 次 `GetProcAddress` 仅加载 `Magnification.dll`（`MagInitialize` / `MagUninitialize` / `MagShowSystemCursor`）；未见 `CreateWindowInBand`、`SetWindowBand`、`GetWindowBand` 或任务栏缩略图禁用逻辑。
3. `1.4.0-rc4` 在 `agent.py` 的 `prepare_agent_token()` 中为代理主令牌设置 `TokenUIAccess = 1`（优先使用当前 SYSTEM 副本，失败时回退到目标会话 `winlogon.exe` 令牌），并记录 `AdjustTokenPrivileges` 误差及 `GetTokenInformation(TokenUIAccess)` 回读值；窗口 `prepare()` 补上 `DWMWA_EXCLUDED_FROM_PEEK`，继续保留 `LWA_ALPHA` 全不透明度。
4. 实机验证仍需以管理员确认 UAC 安装 `dist\UU自定义屏保-1.4.0-rc4-安装程序.exe`，并在开启 UU 隐私屏保时核对 `launcher.log` / `agent.log` 的 `ui_access=True`、自定义窗口 `Band 2`、悬停任务栏图标（`MuMu...` 等）时现场屏是否不显示缩略图且远控端正常可见与操作。
