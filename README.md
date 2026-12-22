<div align="center">

  <img src="assets/icon.png" alt="UU 自定义屏保" width="96" height="96">

  <h1>UU 自定义屏保</h1>

  <p><strong>把网易 UU 远程的隐私屏保换成图片、GIF、轮播或纯黑画面；现场屏幕严密遮挡，远控端照常可见可操作。</strong></p>

  <p>
    <a href="https://github.com/breakvex/uu-custom-screensaver/releases/latest">
      <img src="https://img.shields.io/github/v/release/breakvex/uu-custom-screensaver?include_prereleases&style=flat-square&label=Release" alt="Latest Release">
    </a>
    <a href="https://github.com/breakvex/uu-custom-screensaver/releases">
      <img src="https://img.shields.io/github/downloads/breakvex/uu-custom-screensaver/total?style=flat-square&label=Downloads" alt="Downloads">
    </a>
    <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20macOS-2b2d30?style=flat-square" alt="Platform">
    <a href="https://github.com/breakvex/uu-custom-screensaver/actions/workflows/build-macos.yml">
      <img src="https://img.shields.io/github/actions/workflow/status/breakvex/uu-custom-screensaver/build-macos.yml?style=flat-square&label=macOS%20Build" alt="macOS Build">
    </a>
  </p>

  <p>
    <a href="#效果预览">效果预览</a> •
    <a href="#功能特性">功能特性</a> •
    <a href="#平台支持与下载">下载与安装</a> •
    <a href="#常见问题与安全说明">常见问题</a> •
    <a href="#原理与技术记录">原理</a> •
    <a href="#从源码构建">源码构建</a>
  </p>

</div>

---

## 效果预览

<p align="center">
  <img src="docs/panel.png" width="760" alt="UU 自定义屏保主界面（纯黑运行态与壁纸待机态）">
</p>

| 常见自制覆盖层（Band 1） | 本工具（Band 2 / UIAccess） |
| --- | --- |
| 鼠标悬停任务栏图标时，现场屏会透出应用缩略图 | 通过 `TokenUIAccess` 获得 Band 2 层级，遮挡任务栏悬停缩略图 |
| 依赖高频抢置顶，切换窗口时容易闪烁 | 与 UU 原生隐私窗口同层，并通过捕获排除保持远控端可见 |

---

## 功能特性

- **多种素材**：静态图片（JPG / PNG / WEBP / BMP）、动态 GIF 循环播放、多图按文件名轮播（1–300 秒间隔），以及一键纯黑背景。
- **极简界面**：双卡片无多余文案，单屏不显示冗余显示器选项；接入多块显示器后自动展开主屏 / 副屏选择，支持单独选图、显示方式或排除覆盖。
- **OLED 保护**：可选像素位移（每分钟微移约 2 个物理像素），降低静态画面烧屏风险。
- **自定义安装路径兼容**：UU 远程无论安装在 `Program Files` 还是其他盘符目录都能识别（支持 `HKLM` 注册表与离线网易 Authenticode 签名校验）。
- **可恢复机制**：先完成覆盖层绘制、捕获排除与 Band 2 校验再移走 UU 原生窗口；暂停、退出或异常崩溃后按恢复记录自动还原。
- **静态导出**：一键导出 `2560×1440` PNG，可直接上传到 UU 原生隐私屏保（Windows / macOS 均支持）。

---

## 平台支持与下载

| 平台 | 能力范围 | 下载 |
| --- | --- | --- |
| **Windows 10 2004+ / Windows 11 x64** | 完整自动替换隐私屏保、Band 2 层级校验、多屏控制、GIF / 轮播、PNG 导出 | [最新安装程序 (.exe)](https://github.com/breakvex/uu-custom-screensaver/releases/latest) |
| **macOS** | 本机预览、素材与 OLED 位移配置、PNG 导出（远控隐私保护由 UU 原生提供） | [Releases / Actions](https://github.com/breakvex/uu-custom-screensaver/releases) |

> **当前版本校验信息**
> - 安装包：`UU-custom-screensaver-1.4.0-rc9-setup.exe`（`45,782,016` 字节，约 `43.7 MB`）
> - SHA-256：`81325D3D25DF23D0E68CF07B8427E33095A66CAE2C7A8CE2E0CDBFC10C577678`
> - 环境要求：已安装网易 UU 远程；Windows 版已内置 Python 与 VC++ 运行库，无需额外安装依赖。

---

## 快速上手

1. 前往 [Releases](https://github.com/breakvex/uu-custom-screensaver/releases/latest) 下载安装程序。
2. 双击运行并确认 UAC（程序未签名，如弹出 SmartScreen，点「更多信息 → 仍要运行」）。
3. 在面板中点「纯黑」或「选择图片」，确保「自动替换」处于开启状态。
4. 开启网易 UU 远程的普通隐私屏保，预览卡左下角变为绿色 **「运行中」** 即已生效。
5. 可随时点「预览」检查效果，或按 `Ctrl+Alt+S` 手动切换显示 / 隐藏；关闭窗口会驻留系统托盘继续守护。

---

## 常见问题与安全说明

<details>
<summary><b>为什么会弹出 SmartScreen 或杀毒软件提醒？</b></summary>

本项目为个人开源工具，尚未购买商业代码签名证书，新构建的 `.exe` 容易触发 Windows SmartScreen（点「更多信息 → 仍要运行」）或安全软件启发式提示。全部源码在本仓库公开，可自行核对 SHA-256 或从源码构建。
</details>

<details>
<summary><b>为什么需要管理员权限和 SYSTEM 计划任务？</b></summary>

Windows 10/11 的任务栏悬停缩略图等界面位于更高的窗口层级（Band），普通进程创建的窗口无法覆盖。本程序通过计划任务启动的守护启动器为代理令牌开启 `TokenUIAccess`（与 UU 远程自身实现一致，详见 [UU-REA.md](UU-REA.md)），使自定义覆盖层进入 Band 2。不想继续使用时，可在面板「守护组件」行直接点「卸载」。
</details>

<details>
<summary><b>如何确保不会误操作其他软件的窗口？</b></summary>

代理仅在窗口类名/标题匹配且进程路径位于 `Program Files`、`HKLM` 注册表登记的 UU 服务/卸载目录，或通过离线网易 Authenticode 数字签名校验时才会执行替换。
</details>

<details>
<summary><b>UU 远程增强隐私模式支持吗？</b></summary>

增强隐私模式可能在独立桌面运行，当前版本主要面向 UU 普通隐私屏保。
</details>

---

## 原理与技术记录

关于 UU 远程隐私窗口的 Band 2 层级、捕获排除（`WDA_EXCLUDEFROMCAPTURE`）、`DWMWA_EXCLUDED_FROM_PEEK`、`TokenUIAccess` 与实机验证边界的完整记录，见 [UU-REA.md](UU-REA.md)。

---

## 从源码构建

### Windows

需要 Python 3.12+ 与 PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6-Essentials PyInstaller
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --distpath dist-dir --workpath build-dir package-dir.spec
```

### macOS

```bash
bash build-macos.sh
```

---

## 致谢与免责声明

- 本项目初始版本参考并衍生自开源仓库 [zy2755/uu-custom-screensaver](https://github.com/zy2755/uu-custom-screensaver)，在此基础上扩展了 macOS 预览、GIF / 多图轮播、可恢复覆盖、Band 2（`TokenUIAccess`）层级支持、自定义安装目录与网易数字签名校验、极简 UI 重构及新机安装脚本修复。
- 本项目为非官方第三方开源工具，与网易及网易 UU 远程官方无任何隶属或合作关系。涉及 Windows 非公开窗口层级行为，请自行评估兼容性后使用；反馈问题时请附上 `C:\Program Files\UU自定义屏保\runtime\launcher.log` 与 `agent.log` 的关键报错行。
