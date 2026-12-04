# UU 自定义屏保

在网易 UU 远程的 Windows 被控端运行。开启 UU 普通隐私屏保时，现场显示器可以显示自定义图片，远端通过支持 Windows 捕获排除的路径继续看到桌面。

macOS 提供本机动态预览和静态素材导出。要在远控会话中有隐私保护，请把导出的 PNG 上传到 UU 原生隐私屏保。

## Windows 使用方法

1. 在被控端运行 `dist\UU自定义屏保.exe`。
2. 在「默认」配置里选图、拖入素材或点「纯黑背景」。选一张 GIF 会循环播放。一次选择多张图片会按文件名轮播，间隔可设为 1–300 秒。同一次选入的 GIF 在幻灯片中使用第一帧。
3. 选择具体显示器，可分别设置素材、显示方式和 OLED 像素位移。位移开启后每分钟移动约 2 个物理像素。点「使用默认」可取消该屏的单独设置。
4. 取消勾选「屏保开启时覆盖此屏」可从替换中排除该屏。其他屏幕替换生效时，被排除的显示器会露出桌面。全部取消时保留 UU 原屏保。
5. 用「预览」检查所选屏幕。选择「默认」时同时预览所有已启用的覆盖，点击屏幕退出。`Ctrl+Alt+S` 可手动显示或隐藏。
6. 点「安装」或「更新」并确认 UAC。随后开启 UU 的普通隐私屏保，面板会显示等待、生效、暂停或失败原因。退出面板后，计划任务仍负责自动替换。
7. 在面板或托盘中暂停替换，或在面板里卸载守护组件。升级原版守护组件前，先关闭 UU 隐私屏保。

首次打开新面板时，如果能读取旧版配置和原图，就会生成缓存。之后可以移动或删除原图。素材和配置保存在 `C:\ProgramData\UUPrivacyScreensaver`。屏幕设置使用 Windows 显示设备名，Windows 重新编号后可以在面板中调整。

## 守护与恢复

计划任务以 SYSTEM 启动守护程序，并在活动控制台用户的桌面启动代理。代理核对隐私窗口的类名或标题与所属进程，当前接受 Program Files 下的 `GameViewerServer.exe` 和 `GameViewer.exe`。模拟窗口由单独的测试代理识别。

选中的显示器全部完成覆盖绘制并通过捕获排除回读后，代理才记录 UU 窗口的身份和原坐标，再移走原窗口。暂停、卸载或替换失败时，先恢复 UU 窗口再撤下覆盖层。若代理进程异常退出，恢复记录会在同一桌面会话内由重新启动的代理处理，退出到重启之间可能短暂露出桌面。

普通权限面板负责图片解码和尺寸归一化。每组最多导入 300 张幻灯片或 300 帧 GIF，画面会自动缩放以限制像素缓存体积。SYSTEM 代理读取经过尺寸、长度和校验和检查的固定像素格式。恢复记录、状态及日志保存在 `C:\Program Files\UU自定义屏保\runtime`。

自动替换需要 Windows 10 2004 或更新版本，并依赖 DWM 和远控软件的捕获路径。UU 增强隐私模式可能在另一桌面运行。

## macOS 预览版

Mac 版支持拖入静态图片或 GIF、多图轮播、逐屏配置显示方式和 OLED 像素位移。点击预览画面或按 Esc 退出。选择「导出 UU 图片」会把当前屏幕配置的首帧保存为 PNG，可在网易 UU 的隐私屏保设置中上传。

本机预览可能出现在录屏或 UU 远控画面中。远控时的隐私保护由 UU 的原生屏保提供。配置与缓存保存在 `~/Library/Application Support/UUPrivacyScreensaver`。

在 Mac 上用 Python 3.12 运行 `bash build-macos.sh`，生成 `dist/UUCustomScreensaver.app` 和 `dist/UUCustomScreensaver-macOS.zip`。产物架构跟随实际运行脚本的 Python。也可以在自己的 GitHub 仓库里手动运行 **Build macOS preview**，分别构建 Apple Silicon 和 Intel 包。这两种构建入口生成的是用于测试的本地签名包，面向公众分发时还需进行 Developer ID 签名和公证。

## 源码与打包

在 Windows 上使用 Python 3.12 或 3.14 和 PowerShell 7。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install PySide6-Essentials
.\.venv\Scripts\python app.py
.\build.ps1
.\.venv\Scripts\python -m unittest -v
```

发布构建默认使用独立的 `.venv\release` 环境。也可以用 `-PythonExecutable` 指定已装好依赖的 Python。`package.spec` 保留 Windows 平台插件与应用使用的图像插件。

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
