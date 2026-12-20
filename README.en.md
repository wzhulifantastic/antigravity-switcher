# Antigravity Switcher

[简体中文](./README.md) | **English**

A lightweight Windows desktop utility built with Python + `pywebview` for one-click switching of Google Antigravity App configuration between **Micu API Proxy mode** and **Google Official Direct mode**.

## UI Preview

![Antigravity Switcher UI Preview](docs/preview.png)

## Features

- **Frosted-Glass UI & Bilingual i18n (ZH / EN)**: Fixed `780×500` window built with 100% offline standard CSS (zero external CDN dependencies), instant `中 / EN` language toggle persisted locally, macOS-style segmented control, API key mask/reveal toggle, and preset model selector (`gemini-4-neon`, `gemini-4-hydrogen`, `gemini-4-carbon`, `gemini-helium`, plus thinking effort levels).
- **Custom Model Manager (No Rebuild Required)**: Click `+ Custom Models` to batch-enter multiple model IDs (newline or comma separated, with optional `-low / -medium / -high / -xhigh` thinking effort expansion) and add them straight to the dropdown list and `admin_settings.json`. Also supports one-click **Sync GitHub Presets** from [`models.json`](./models.json) — when new models launch, just edit `models.json` on GitHub without rebuilding the `.exe`.
- **4-State Character Portraits**: Built-in Gemini-chan portraits (idle / proxy / official / error) with SVG fallback and hot-swap override via `ui/assets/*.png` next to the executable.
- **Automatic UAC Elevation & Clean Config Handling**: Safely reads/writes `C:\ProgramData\Antigravity\admin_settings.json` (UTF-8 without BOM) and cleans up the file and empty parent folder when switching back to Official mode.
- **Smart Client Lifecycle Management**:
  - **When running**: Records the main executable path, safely restarts Antigravity (excluding the switcher itself), and launches it unelevated via `explorer.exe` so drag-and-drop into the IDE continues working.
  - **When closed**: Auto-discovers `Antigravity.exe` via cache, Windows Registry, `PATH`, shortcuts (`.lnk`), and common install directories; falls back to auto-capturing the path on the next manual launch.

## Configuration Paths

- **Antigravity System Gateway Config**: `C:\ProgramData\Antigravity\admin_settings.json`
  - Written (UTF-8 without BOM) in Micu Proxy mode; deleted automatically along with its empty parent directory when restoring Google Official mode.
- **Switcher Local State (API Key / Default Model / Custom Models / Language / Client Path)**: `%APPDATA%\AntigravitySwitcher\local_state.json`
  - Typically resolves to `C:\Users\<Username>\AppData\Roaming\AntigravitySwitcher\local_state.json`.
  - Stored outside the executable folder so placing the `.exe` on the Desktop leaves no clutter; automatically migrates legacy `local_state.json` next to the executable on first launch.

## Tech Stack

- **Desktop Container & Backend**: Python 3 + [`pywebview`](https://pywebview.flowrl.com/) (Edge WebView2 via `pythonnet` / `clr_loader` on Windows, communicating over JS Bridge)
- **Frontend UI**: Vanilla HTML5 + standard CSS3 + Vanilla JavaScript (fully inlined, zero external CDN dependencies, built-in SVG portrait fallback, lightweight ZH/EN i18n dictionary)
- **System & Process Management**:
  - [`psutil`](https://github.com/giampaolo/psutil): Client process inspection, restart, and fixed-drive scanning
  - Windows native APIs: `ctypes` (Win32 UAC detection & elevation), `winreg` (registry path discovery), pure-Python `.lnk` binary target extraction, and unelevated `explorer.exe` launch
- **Testing, Packaging & CI/CD**: Python `unittest` + `PyInstaller` (single-file `.exe` with embedded UAC manifest) + GitHub Actions (CI testing, packaging, and GitHub Releases)

## Directory Structure

```text
antigravity-switcher/
├── .github/workflows/ci-cd.yml   # GitHub Actions CI/CD test, build & release workflow
├── docs/
│   └── preview.png               # README UI preview (not bundled into exe)
├── main.py                       # Backend entry, UAC elevation, SwitcherAPI, process/path discovery
├── models.json                   # Remote preset model catalog (edit on GitHub for hot sync)
├── requirements.txt              # Python dependencies
├── AntigravitySwitcher.spec      # PyInstaller packaging spec
├── scripts/verify_ci.py          # CI UI & packaged exe verification script
├── tests/test_switcher.py        # Unit tests
├── README.md                     # Chinese documentation
├── README.en.md                  # English documentation
└── ui/
    ├── index.html                # Frontend UI (inline CSS + JS + i18n)
    └── assets/                   # Portrait PNGs and app icon
```

## Local Development & Testing

```powershell
pip install -r requirements.txt
python -m unittest discover -s tests -v
python main.py
```

## Local Single-File EXE Build

```powershell
pip install pyinstaller
python -m PyInstaller --noconfirm --clean AntigravitySwitcher.spec
```

## CI/CD Automation

- **CI (every Push / Pull Request)**: Runs syntax checks, unit tests, and UI verification on `windows-latest`.
- **Manual Build (Actions → `Run workflow`)**: Runs tests and builds `AntigravitySwitcher.exe` uploaded as an Artifact.
- **CD (pushing a `v*` tag, e.g., `git tag v1.0.9 && git push --tags`)**: Runs tests, builds single-file `AntigravitySwitcher.exe`, and publishes it to GitHub Releases.
