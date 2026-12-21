<p align="center">
  <img src="docs/assets/logo.png" width="88" height="88" alt="HarmonyRelay Logo">
</p>

<h1 align="center">HarmonyRelay</h1>

<p align="center">
  <strong>Home-LAN SMS OTP Frosted-Glass Capsule &amp; Bidirectional SuperHub Companion for HarmonyOS NEXT ↔ Windows</strong>
</p>

<p align="center">
  <a href="https://github.com/lazybuttalented/HarmonyRelay/actions/workflows/build-windows.yml"><img src="https://github.com/lazybuttalented/HarmonyRelay/actions/workflows/build-windows.yml/badge.svg" alt="Build Windows EXE"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-D97757.svg" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/HarmonyOS-NEXT%20(ArkTS)-141413" alt="HarmonyOS NEXT">
</p>

<p align="center">
  <strong>English</strong> | <a href="README_ZH.md">简体中文</a>
</p>

---

**HarmonyRelay** bridges your **HarmonyOS NEXT (API 12+ / 5.x–7.x)** phone with **any Windows 10/11 PC** over your local home Wi-Fi — no cloud servers, no Huawei PC Manager requirement, and no third-party relay accounts.

When a verification code or file arrives from your phone, a translucent **Windows Acrylic frosted-glass capsule** rises smoothly at the bottom of **whichever monitor currently holds your mouse cursor**.

![HarmonyRelay Frosted-Glass Capsules](docs/screenshots/win-capsules.png)

![HarmonyRelay Windows SuperHub Light Mode](docs/screenshots/win-hub-light.png)

<table>
  <tr>
    <td><img src="docs/screenshots/win-otp-dark.png" alt="Dark Mode OTP History"></td>
    <td><img src="docs/screenshots/win-pair-light.png" alt="LAN QR Pairing & Wi-Fi HDC"></td>
  </tr>
  <tr>
    <td align="center">Dark Mode · Verification Code History</td>
    <td align="center">ScanKit QR Pairing &amp; Optional Wi-Fi HDC</td>
  </tr>
</table>

---

## Features

### Windows Desktop Companion (`PySide6` + `FastAPI`)
- **Frosted-Glass OTP Capsule**: Displays only `Sender | Code` in a compact Windows Acrylic pill at the bottom of your active-cursor monitor. Click once to copy and auto-dismiss in **1.5 seconds**; ordinary non-OTP messages stay on your phone, and stale messages (`> 1 min` old) or duplicates (24h history) are filtered automatically.
- **Frosted-Glass File & Image Capsule**:
  - **Single-click image filename**: Instant full-screen Quick-Look overlay (click anywhere or press `Esc`/`Space` to dismiss).
  - **Double-click any filename** (video, PDF, image, archive, etc.): Opens directly in Windows' default associated application.
  - **Minimalist circular icon buttons** with custom hover tooltips: **Copy as real Windows file object (`CF_HDROP`)** (paste directly into WeChat, Explorer, Photoshop, browsers — never a flattened bitmap or plain path), **Save As**, and **Reveal in Explorer**.
- **Bidirectional SuperHub**: Drag and drop text, images, or files from Windows into the window to sync to your phone, or inspect incoming phone items with configurable download directory (`Settings → Save folder`).
- **Warm Editorial UI & System Tray**: Light parchment (`#FAF9F5`) and warm charcoal Dark (`#191917`) themes, silent Windows autostart (`--minimized`), single-instance activation, and zero visual clutter.
- **Home-LAN-Only Security**: Rejects non-RFC1918 public IP traffic (`403`) and protects all endpoints with a locally generated random `X-Relay-Token`.

### HarmonyOS NEXT Native App (`ArkTS` / `ArkUI`)
- **4-Tab Immersive Edge-to-Edge UI**: **OTP (`验证码`)**, **SuperHub (`中转站`)**, **Pair (`配对`)**, and **Settings (`设置`)** with full-screen status/navigation avoid-area handling.
- **Zero-Developer-Mode Consumer Features**:
  - System **`PasteButton`** 1-tap OTP extraction & forwarding (filters out non-OTP clipboard text).
  - **SuperHub Drag-In (`onDrop`) & Drag-Out (`onDragStart` + `DATA_HUB`)** plus **System Share (`ohos.want.action.sendData`)** integration.
  - Inline image previews, full-screen tap zoom, and **`SaveButton`** 1-tap direct save to the HarmonyOS Gallery.
  - Tap received videos or documents to open with external HarmonyOS apps (`ohos.want.action.viewData`).
  - **`ScanKit`** QR code pairing with one scan.
- **Zero-Install Mobile Web Bridge**: Don't want to build the `.hap` right away? Scan the Windows QR code with your phone browser to use the built-in LAN web bridge immediately.

### Optional Background Auto-OTP Mode (Wi-Fi HDC)
HarmonyOS NEXT retail builds restrict third-party apps from reading SMS or clipboard silently in the background. If you want **hands-free automatic OTP popups even after swiping away the phone app**, pair your phone's Developer Options **Wireless Debugging (`IP:Port`)** on the **Pair** tab. HarmonyRelay listens to an ultra-lightweight LAN `hdc hilog` SMS event stream and pops up fresh OTP codes automatically.

---

## Architecture

```mermaid
flowchart LR
    subgraph Phone["HarmonyOS NEXT Phone"]
        APP["Native ArkTS App\n(PasteButton / SuperHub / Share / ScanKit)"]
        SMS["System SMS & Banner\n(Optional Wi-Fi HDC hilog)"]
    end

    subgraph LAN["Home Wi-Fi LAN Only (RFC1918 + X-Relay-Token)"]
        API["FastAPI Server :19876"]
        HDC["Event-Driven HDC Watcher"]
    end

    subgraph PC["Windows 10 / 11 PC"]
        HUB["Main Window & System Tray\n(PySide6 · Light/Dark)"]
        OTP_CAP["Frosted-Glass OTP Capsule\n(Active Cursor Monitor · 1.5s)"]
        FILE_CAP["Frosted-Glass File Capsule\n(Preview / Double-Click Open / CF_HDROP)"]
    end

    APP -- "HTTP + Token" --> API
    SMS -. "Optional LAN HDC" .-> HDC
    API --> HUB
    API --> OTP_CAP
    API --> FILE_CAP
    HDC --> OTP_CAP
```

---

## Quick Start

### 1. Windows Client

#### Option A — Build a Standalone Single-File `HarmonyRelay.exe` (Recommended)

Requires Python 3.11+ on the build machine; the resulting `HarmonyRelay.exe` runs standalone on any Windows 10/11 x64 PC without Python:

```powershell
cd windows
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1 -Bootstrap
```

Or simply double-click `windows\scripts\build_exe.bat` (after creating `.venv`).  
Output: `windows\dist\HarmonyRelay.exe` and `windows\dist\SHA256SUMS.txt`.

> Tip for users in mainland China: pass `-PyPiMirror "https://mirrors.aliyun.com/pypi/simple/"` for faster downloads.

#### Option B — Run from Source

```powershell
cd windows
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe app\main.py
```

### 2. HarmonyOS NEXT Native App

1. Install **DevEco Studio 5.1 / 6.x** and open the `harmonyos/` folder.
2. Open **File → Project Structure → Signing Configs**, sign in with your Huawei ID, and click **Automatically generate signature** (the repository intentionally ships with an empty `signingConfigs: []` and no hardcoded IP/Token).
3. Connect your HarmonyOS NEXT phone and click **Run (`entry`)** to install.
4. Open the **Pair (`配对`)** tab on your phone, tap **Scan QR (`扫码配对`)**, and scan the QR code shown in the Windows **Pair** tab.

> Note: Ensure both your phone and PC are connected to the same home Wi-Fi network, and allow Windows Firewall inbound traffic on port `19876` (Private network) when prompted.

---

## Project Structure

```text
HarmonyRelay/
├── windows/
│   ├── app/
│   │   ├── main.py              # Entry point, single-instance lock & event bridge
│   │   ├── config.py            # %APPDATA%\HarmonyRelay config & auto HDC detection
│   │   ├── lan_server.py        # RFC1918 + Token FastAPI server & mobile Web Bridge
│   │   ├── hdc_watcher.py       # Optional Wi-Fi HDC event-driven SMS OTP watcher
│   │   ├── otp_parser.py        # Smart CN/EN OTP extraction & staleness filter
│   │   ├── storage.py           # Persistent OTP & SuperHub store
│   │   ├── autostart.py         # HKCU\Run silent autostart helper
│   │   ├── ui/                  # MainWindow, OtpPopupBar, HubPopupBar, Tray, Design
│   │   ├── web/index.html       # Zero-install mobile web fallback
│   │   └── assets/              # App icon (.ico / .png)
│   ├── packaging/
│   │   └── HarmonyRelay.spec    # PyInstaller single-file spec
│   ├── scripts/
│   │   ├── build_exe.ps1        # One-click single-file EXE builder + SHA-256
│   │   └── build_exe.bat
│   ├── tests/
│   │   └── test_otp_and_api.py  # OTP parser, staleness & LAN security tests
│   └── pyproject.toml
├── harmonyos/
│   ├── AppScope/                # Bundle config & app icon
│   ├── entry/src/main/
│   │   ├── module.json5         # Permissions & System Share skills
│   │   └── ets/
│   │       ├── entryability/    # Full-screen immersive window & share intent handler
│   │       ├── model/           # OtpParser & RelayClient
│   │       └── pages/Index.ets  # 4-tab ArkUI interface
│   └── build-profile.json5      # Clean template (no personal signing credentials)
├── docs/
│   ├── assets/logo.png
│   └── screenshots/
├── .github/workflows/
│   └── build-windows.yml        # CI unit tests & Windows single-file EXE build
├── README.md
├── README_ZH.md
└── LICENSE
```

---

## Development & Tests

```powershell
cd windows
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe tests\test_otp_and_api.py
```

---

## Privacy & Security

- **100% Local LAN**: All OTPs, clipboard text, images, and files stay strictly inside your home Wi-Fi. No analytics, telemetry, or cloud relays.
- **Private-IP & Token Gate**: Requests from non-private IPs are rejected (`403 Forbidden`), and every API endpoint verifies `X-Relay-Token` (`401 Unauthorized`).
- **Runtime Data Isolation**: Windows configuration, history, and default received files are stored under `%APPDATA%\HarmonyRelay` (never inside the repository).

---

## License

[MIT](LICENSE) © 2026 lazybuttalented
