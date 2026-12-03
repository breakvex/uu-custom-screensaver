# UU 自定义屏保

在网易 UU 远程的 Windows 被控端运行。开启 UU 普通隐私屏保时，现场显示器可以显示自定义图片，远端通过支持 Windows 捕获排除的路径继续看到桌面。

## 使用方法

1. 在被控端运行 `dist\UU自定义屏保.exe`。
2. 在「默认」配置里选择、拖入图片或点「纯黑背景」，再选择裁切、完整显示或拉伸。选择具体显示器后，可以单独设置图片和显示方式。点「使用默认」可以取消该屏幕的单独设置。
3. 点「预览」查看所选屏幕。选择「默认」时会按各屏幕当前配置一起预览，点击覆盖窗口退出。也可用 `Ctrl+Alt+S` 手动显示或隐藏。
4. 点「安装」并确认 UAC。随后开启 UU 的普通隐私屏保，面板会显示等待、生效、暂停或失败原因。退出面板后，计划任务仍负责自动替换。
5. 在面板或托盘中暂停替换，或在面板里卸载守护组件。升级原版守护组件前，先关闭 UU 隐私屏保。

首次打开新面板时，如果能读取旧版配置和原图，就会生成缓存。之后可以移动或删除原图。素材和配置保存在 `C:\ProgramData\UUPrivacyScreensaver`。屏幕设置使用 Windows 显示设备名，Windows 重新编号后可以在面板中调整。

## 守护与恢复

计划任务以 SYSTEM 启动守护程序，并在活动控制台用户的桌面启动代理。代理核对隐私窗口的类名或标题与所属进程，当前接受 Program Files 下的 `GameViewerServer.exe` 和 `GameViewer.exe`。模拟窗口由单独的测试代理识别。

所有显示器的覆盖窗口绘制成功、通过捕获排除回读后，代理才记录 UU 窗口的身份和原坐标，再移走原窗口。暂停、卸载或替换失败时，先恢复 UU 窗口再撤下覆盖层。若代理进程异常退出，恢复记录会在同一桌面会话内由重新启动的代理处理，退出到重启之间可能短暂露出桌面。

普通权限面板负责图片解码和尺寸归一化。SYSTEM 代理读取经过尺寸、长度和校验和检查的固定像素格式。恢复记录、状态及日志保存在 `C:\Program Files\UU自定义屏保\runtime`。

自动替换需要 Windows 10 2004 或更新版本，并依赖 DWM 和远控软件的捕获路径。UU 增强隐私模式可能在另一桌面运行。

## 源码与打包

在 Windows 上使用 Python 3.14 和 PowerShell 7。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install PySide6
.\.venv\Scripts\python app.py
.\build.ps1
.\.venv\Scripts\python -m unittest -v
```

## 本地验证

从同一仓库目录在三个 PowerShell 窗口执行以下设置。用独立目录保存一次性配置。

```powershell
$env:UU_SCREENSAVER_DATA_DIR = Join-Path $PWD '.testdata'
# 窗口一，在面板中设置图片或纯黑背景
.\.venv\Scripts\python app.py
# 窗口二，启动普通权限的测试代理
.\.venv\Scripts\python app.py --agent --test-mode
# 窗口三，打开模拟隐私窗口
.\.venv\Scripts\python app.py --test-window --seconds 20
```

模拟模式可验证活动状态、逐屏覆盖和暂停恢复。真实验收时，在被控端运行打包版并安装守护组件，从另一台设备建立 UU 会话，同时观察现场屏幕和远控画面。验证远端能看到桌面并可以点击，再在 UU 隐私屏保开启时暂停替换，确认现场回到 UU 原屏保。
