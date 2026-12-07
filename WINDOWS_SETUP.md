# TikTok Studio Pro — Windows Desktop Release (Option 1)

## Installing on Any Windows 10 / 11 PC
1. Download **`TikTokStudioPro-Setup-<VERSION>.exe`** from the GitHub Releases page (~4–5 MB).
2. Double-click the installer, choose the install location (default: `%LocalAppData%\TikTokStudioPro`), and click **Install**.
   - Automatically creates **Desktop** and **Start Menu** shortcuts and registers a standard **Windows Uninstall** entry.
   - **Zero automatic heavy downloads:** PyTorch, Demucs, and Voice Alignment models are **not** downloaded during setup.
3. Launch **TikTok Studio Pro** from the Desktop shortcut (`TikTokStudioPro.exe`).
   - Runs natively with a custom app icon and **System Tray** menu (no black terminal windows).
   - Right-click the tray icon anytime to open **Video Editor**, **Photo Editor Pro**, or **Exit & Stop Server**.
4. Inside the app, click **`AI Models`** in the top bar whenever you want to download optional AI engines (with exact sizes shown and explicit permission required before any download starts).

## Building the `.exe` Installer (Developer)
Run **`build_exe.bat`** to generate:
- `TikTokStudioPro.exe` (native Windows app launcher)
- `dist\TikTokStudioPro-Setup-<VERSION>.exe` (standalone Windows GUI Setup Wizard)

## Releasing a New Update to All PCs (Developer)
Run **`release_version.bat`**, enter the new version (e.g. `1.1.0`), and attach the generated `dist\TikTokStudioPro-Setup-1.1.0.exe` to the GitHub Release page. Every installed PC will automatically see **`Update v1.1.0`** in the top header and can click **`Update Now`**.
