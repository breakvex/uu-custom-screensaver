# README Template (`breakvex/uu-custom-screensaver`)

Replace `<VERSION>`, `<SIZE>`, `<SHA256>`, and screenshot paths after verifying the actual release assets and files on disk. Remove the License section badge until a real `LICENSE` file is committed.

```markdown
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
    <a href="#-效果预览">效果预览</a> •
    <a href="#-功能特性">功能特性</a> •
    <a href="#-下载与安装">下载与安装</a> •
    <a href="#-常见问题与安全说明">常见问题</a> •
    <a href="#-原理与技术记录">原理</a> •
    <a href="#-从源码构建">源码构建</a>
  </p>

</div>

---

## 效果预览

<!-- 将截图提交到 docs/ 后启用；确保不包含个人路径、用户名或无关窗口 -->
<p align="center">
  <img src="docs/panel.png" width="420" alt="主面板界面">
</p>

| 常见自制覆盖层（Band 1） | 本工具（Band 2 / UIAccess） |
| --- | --- |
| 鼠标悬停任务栏图标时，现场屏容易透出缩略图预览 | 与 UU 原生隐私窗口同层（Band 2），遮挡任务栏悬停缩略图 |
| 依赖持续抢置顶，切换窗口时容易闪烁 | 原生窗口层级隔离，同时通过捕获排除保持远控端可见 |

---

## 功能特性

- **多种素材**：静态图片（JPG / PNG / WEBP / BMP）、动态 GIF 循环播放、多图按文件名轮播（1–300 秒间隔），以及一键纯黑背景。
- **逐屏控制**：单屏保持极简界面；接入多块显示器后自动展开主屏 / 副屏选项，可分别选图、设置显示方式或排除某块屏幕。
- **OLED 保护**：可选像素位移（每分钟微移约 2 个物理像素），降低静态画面烧屏风险。
- **自定义安装路径兼容**：支持 UU 远程安装在 `Program Files` 或其他自定义盘符目录（通过注册表与离线网易数字签名校验）。
- **可恢复机制**：先完成覆盖层绘制、捕获排除与层级校验再移走 UU 原生窗口；暂停、退出或异常崩溃后按恢复记录自动还原。
- **静态导出**：支持一键导出 `2560×1440` PNG，可直接上传到 UU 原生隐私屏保（Windows / macOS 均可用）。

---

## 平台支持与下载

| 平台 | 能力范围 | 下载 |
| --- | --- | --- |
| **Windows 10 2004+ / Windows 11 x64** | 完整自动替换隐私屏保、Band 2 层级校验、多屏控制、GIF/轮播、PNG 导出 | [最新安装程序 (.exe)](https://github.com/breakvex/uu-custom-screensaver/releases/latest) |
| **macOS** | 本机预览、素材与 OLED 位移配置、PNG 导出（远控隐私保护由 UU 原生提供） | [GitHub Actions / Releases](https://github.com/breakvex/uu-custom-screensaver/releases) |

> **当前版本校验信息（发布时填写）**
> - 安装包：`UU自定义屏保-<VERSION>-安装程序.exe`（`<SIZE>`）
> - SHA-256：`<SHA256>`

---

## 快速上手（Windows）

1. 前往 [Releases](https://github.com/breakvex/uu-custom-screensaver/releases/latest) 下载安装程序。
2. 双击运行并确认 UAC（程序未签名，如弹出 SmartScreen，点「更多信息 → 仍要运行」）。
3. 在面板中点击「纯黑」或「选择图片」，确保「自动替换」处于开启状态。
4. 开启网易 UU 远程的普通隐私屏保，状态胶囊变为绿色「运行中」即已生效。
5. 可随时点「预览」检查效果，或按 `Ctrl+Alt+S` 手动切换显示 / 隐藏；关闭窗口会驻留系统托盘继续守护。

---

## 常见问题与安全说明

<details>
<summary><b>为什么会弹出 SmartScreen 或杀毒软件提醒？</b></summary>

项目为个人开源工具，尚未购买商业代码签名证书，新版本 `.exe` 容易触发 Windows SmartScreen（点「更多信息 → 仍要运行」）或安全软件启发式提醒。所有源码均在本仓库公开，可自行核验 SHA-256 或从源码构建。
</details>

<details>
<summary><b>为什么需要管理员权限和 SYSTEM 计划任务？</b></summary>

Windows 10/11 的任务栏缩略图等界面位于更高的窗口层级（Band），普通进程创建的窗口无法覆盖。本程序通过计划任务启动的守护启动器为代理令牌开启 `TokenUIAccess`（与 UU 远程自身方式一致，见 [UU-REA.md](UU-REA.md)），使自定义覆盖层达到 Band 2。不想继续使用时可在面板「守护组件」行直接点「卸载」。
</details>

<details>
<summary><b>如何确认不会误操作其他软件的窗口？</b></summary>

代理仅在窗口类名/标题匹配且进程路径位于 `Program Files`、`HKLM` 注册的 UU 服务/卸载目录，或通过离线网易 Authenticode 签名校验时才执行替换。
</details>

<details>
<summary><b>UU 远程增强隐私模式支持吗？</b></summary>

增强隐私模式可能在独立桌面运行，当前版本主要面向 UU 普通隐私屏保。
</details>

---

## 原理与技术记录

关于 UU 远程隐私窗口的层级（Band 2）、捕获排除（`WDA_EXCLUDEFROMCAPTURE`）、`TokenUIAccess` 与实机测试边界的详细记录，见 [UU-REA.md](UU-REA.md)。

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

## 免责声明

本项目为非官方第三方开源工具，与网易及网易 UU 远程官方无任何隶属或合作关系。涉及 Windows 非公开窗口层级行为，请自行评估兼容性后使用；如有问题欢迎提交 Issue 并附上 `C:\Program Files\UU自定义屏保\runtime\launcher.log` 与 `agent.log` 的关键报错行。

## 开源协议

<!-- 添加 LICENSE 文件后再替换为实际协议链接 -->
待补充 `LICENSE` 文件。
```

---

## Ready-to-Use GitHub Metadata

- **About description**:
  `将网易 UU 远程隐私屏保替换为自定义图片、GIF、轮播或纯黑画面（Band 2 不漏任务栏缩略图，远控端照常可见）`
- **Suggested Topics**:
  `uu-remote` `privacy-screen` `screensaver` `windows` `windows-11` `macos` `pyside6` `desktop-utility`
- **Social Preview (`1280×640`)**:
  Dark `#141416` background, Logo 2 on the left + title + 1-line tagline, clean panel screenshot (`480×574`) angled or framed on the right.
