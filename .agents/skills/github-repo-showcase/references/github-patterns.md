# How Popular Open-Source Desktop Utilities Present Themselves on GitHub

Patterns observed across high-star Windows/macOS desktop utilities (e.g., TrafficMonitor, Snipaste, PowerToys, LosslessCut, Fluent/Tauri utilities).

## 1. The 10-Second Above-the-Fold Formula

Visitors decide within ~10 seconds whether to star, download, or close the tab. Strong repos show all 5 elements without scrolling:

1. **Centered Icon + Project Name** (`<div align="center">` + `assets/icon.png` at `88–112px`).
2. **One-line Value Proposition**: Concrete *problem -> outcome*, not tech stack jargon.
   - Weak: "A PySide6 Win32 overlay tool using SetWindowDisplayAffinity."
   - Strong: "把网易 UU 远程的隐私屏保换成自定义图片、GIF 或纯黑画面，现场屏幕不漏缩略图，远控端照常可见可操作。"
3. **3–5 Clean, Real Badges** (`style=flat-square`, all truthful):
   - Latest Release (`img.shields.io/github/v/release/breakvex/uu-custom-screensaver`)
   - Total Downloads (`img.shields.io/github/downloads/breakvex/uu-custom-screensaver/total`)
   - Platform (`Windows 10/11 · macOS`)
   - Build workflow status (only for existing `.github/workflows/*.yml`, e.g., `build-macos.yml`)
   - License (**only after adding a real `LICENSE` file**)
4. **Compact Anchor Navigation**: `效果演示 · 功能特性 · 下载安装 · 常见问题 · 原理与安全 · 从源码构建`
5. **Hero Visual**: Real app screenshot (or 3–5 MB GIF demonstrating the exact flow). Place the app UI screenshot + real-world privacy effect side-by-side when the visual payoff is the main differentiator.

## 2. Information Architecture (End-User First)

| Order | Section | Why it matters |
| --- | --- | --- |
| 1 | Hero + Screenshot/GIF | Instant proof the tool is real and polished. |
| 2 | Why / Pain Point (3 bullets or Before/After table) | Explain the exact pain (e.g., native screen only static; Band 1 overlays leak taskbar hover thumbnails on Win11). |
| 3 | Core Features | Short bold-lead bullets (<= 6–8 items). |
| 4 | Platform Compatibility & One-Click Download | Table comparing Windows vs macOS + direct link to `releases/latest` + installer size & SHA-256. |
| 5 | Quick Start (3–5 numbered steps) | Get a non-developer running in under 1 minute. |
| 6 | Trust, SmartScreen & Antivirus FAQ | Essential for unsigned Windows utilities that register tasks or use privileged APIs. |
| 7 | Safety & Architecture Summary | Builds trust for power users (e.g., rollback journal, capture exclusion verification, NetEase signature check, `TokenUIAccess`). |
| 8 | Build from Source / Local Test | Placed *below* all user sections for contributors. |
| 9 | Disclaimer & License | Clear "unofficial third-party tool" statement + license. |

## 3. Windows Utility Trust Patterns (Crucial for Download Conversion)

Unsigned Windows `.exe` tools face immediate skepticism. Popular open-source projects defuse this honestly instead of ignoring it:

- **SmartScreen note right under the download link**: Explain clearly that the binary is unsigned (no paid EV cert), so SmartScreen shows "Windows 已保护你的电脑" -> click「更多信息 → 仍要运行」.
- **Publish SHA-256 checksums** in every Release so users can verify download integrity.
- **Explain elevated permissions transparently**: Briefly state *why* Administrator/UAC and a `SYSTEM` scheduled task are required (`TokenUIAccess` for Band 2 coverage, plus restoring the native UU window on crash/exit).
- **Explain anti-spoofing safeguards**: Mention how the tool validates UU Remote (`Program Files`, `HKLM` registry, and offline NetEase Authenticode signature check) before touching any window.
- **Link to transparent source code** and explain how to uninstall cleanly.

## 4. Screenshots & GIF Guidelines

- Put public assets in `docs/` or `assets/` and commit them via relative paths (`docs/panel.png`), never temporary or machine-local paths.
- Keep main panel PNG crisp (<= 300 KB) and GIF <= 5 MB (record with ScreenToGif / Kap; trim idle frames).
- For dark UI apps, make sure contrast reads well on **both GitHub Light and Dark themes** (avoid raw transparent outer shadows that vanish or turn muddy; optionally use `<picture><source media="(prefers-color-scheme: dark)" ...></picture>` later).
- Redact personal usernames, desktop icons, chat popups, or local paths (`C:\Users\<real-name>\...`).

## 5. GitHub Repository Settings (Beyond README)

- **About description**: <= 100 chars, searchable keywords (`UU远程`, `隐私屏保`, `Windows`, `Band 2`, `GIF`).
- **Topics**: 5–8 focused tags (`uu-remote`, `privacy-screen`, `screensaver`, `windows`, `macos`, `pyside6`, `desktop-utility`).
- **Social Preview image** (`1280×640` PNG in Repo Settings -> Social preview): Dark neutral background, app icon + title + crisp screenshot, legible at small card size on X/WeChat/Discord.
- **Releases page**: Use semantic tags (`v1.4.0`), attach the installer `.exe` (and macOS zip if published), avoid committing large `.exe` binaries into the git tree itself.
- **Pin & Issue Templates**: Keep Issues tidy with a minimal Bug Report template asking for Windows build, UU Remote version, monitor count, and relevant lines from `runtime\launcher.log` / `agent.log`.
- **Optional bilingual support**: Keep `README.md` in Chinese (since UU Remote's main user base is Chinese-speaking), and only add `README_en.md` if targeting international users.

## 6. Anti-Patterns to Avoid

- Burying the download link below build instructions or reverse-engineering logs.
- Mixing deep internal analysis (keep `UU-REA.md` linked as technical notes rather than pasting into the main README).
- Using fake/broken badges (`license-MIT` when no `LICENSE` file exists, `winget` when not published, `CI passing` if failing).
- Writing walls of text explaining every config flag instead of showing 1 clean screenshot and 4 concise steps.
- Hiding known limitations (e.g., enhanced privacy mode on another desktop, unsigned SmartScreen prompt, multi-monitor untested scenarios).
