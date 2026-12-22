---
name: github-repo-showcase
description: >-
  Write, audit, and polish GitHub repository presentation materials (README.md,
  About description, Topics, Social Preview copy, Release Notes, and community
  launch posts) following patterns used by popular open-source desktop utilities.
  Use this skill when the user asks to introduce, redesign, translate, or review
  the GitHub homepage, README, release page, or public showcase for this repo
  (`breakvex/uu-custom-screensaver`) or a similar Windows/macOS desktop tool.
---

# GitHub Repo Showcase

Learn from high-star open-source desktop utilities (TrafficMonitor, Snipaste, PowerToys, Raycast extensions, Tauri/WinUI tools) so visitors understand **what the tool does, see proof visually, and download safely within 10 seconds**.

Before drafting or editing any showcase text, inspect the repo first — never invent features, badges, licenses, links, or version numbers.

## Reference Files

- [GitHub Presentation Patterns](./references/github-patterns.md): How popular desktop tools structure READMEs, About/Topics, Releases, screenshots/GIFs, badges, and Windows trust disclosures.
- [README Template](./references/readme-template.md): Ready-to-adapt template mapped to `breakvex/uu-custom-screensaver` (`README.md` / optional `README_en.md`).

## Workflow

1. **Audit current repo facts before writing**
   - Read current `VERSION` in `app.py`, `README.md`, `UU-REA.md`, `.github/workflows/`, and git remote (`git remote -v`).
   - Verify which files actually exist before linking them: `LICENSE`, `assets/icon.png`, screenshots/GIFs, installer name, SHA-256 hash, and GitHub Release tags.
   - Separate verified facts from unverified items (e.g., do not claim multi-monitor hardware testing or code signing unless actually done).

2. **Choose the right surface and keep each concise**
   - **About (Repo description & Topics)**: One sharp pain-point sentence (<= 100 chars) + 5–8 searchable topics (e.g., `windows`, `macos`, `screensaver`, `privacy-screen`, `pyside6`, `netease-uu`).
   - **README (Landing page)**: End-user first, developer second. Follow the above-the-fold order from [github-patterns.md](./references/github-patterns.md): Logo -> Title -> One-line value -> Badges (only real ones) -> Anchor nav -> Hero screenshot/GIF -> Before/After or problem-solution -> Core features -> Platform table & download -> Quick Start -> FAQ / SmartScreen / Security -> Recovery / Limitations -> Build from source -> Disclaimer -> License.
   - **Release Notes**: Lead with what changed for users (3–6 bullets), direct download table with file size + SHA-256, SmartScreen note, upgrade tip (exit old tray panel first if needed), and verification status.
   - **Community post** (V2EX / 小众软件 / 少数派 / B站 / 知乎): Lead with the concrete real-world scenario (e.g., local black screen with zero taskbar hover thumbnail leak while remote control stays visible), 1 screenshot/GIF, link to GitHub Releases, honest limits, and invite feedback.

3. **Draft with desktop-utility conversion principles**
   - Put a **real UI screenshot or short GIF** in the first screenful; for this app, pair the compact main panel screenshot with a concise before/after explanation of taskbar hover thumbnails (`Band 2` vs `Band 1`).
   - Keep **end-user download & 3-step usage** above all source-build instructions.
   - Include a clear **Windows vs macOS capability table** so macOS users immediately see that remote privacy protection stays on UU native while the Mac app provides preview + PNG export.
   - Address **trust explicitly** (Windows SmartScreen unsigned notice, why SYSTEM scheduled task + `TokenUIAccess` is needed, how NetEase Authenticode signature/HKLM registry verification prevents spoofing, and linkable source code for audit).
   - Add an **unofficial affiliation disclaimer** (not affiliated with NetEase / UU Remote).
   - Keep copy crisp, scannable, and concrete — avoid marketing fluff, unverified benchmark claims, or bloated walls of text.

4. **Validate before handing off**
   - Every image/file link in `README.md` resolves to an existing tracked path (no absolute local paths like `D:\...` or `C:\Users\...`).
   - Check screenshots contain no private desktop items, personal usernames, tokens, or sensitive paths.
   - Every badge points to the real repo (`breakvex/uu-custom-screensaver`) and does not claim a missing `LICENSE` or nonexistent package manager (`winget`/`scoop`).
   - Version number, installer filename, and SHA-256 match the actual release artifact.
   - Note any follow-up gaps (for example: missing `LICENSE` file, missing tracked screenshot assets, or uncreated GitHub Release tag).
