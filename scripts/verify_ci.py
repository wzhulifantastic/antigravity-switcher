"""CI verification helpers for UI sanity and packaged executable checks."""

from __future__ import annotations

import argparse
from pathlib import Path


def check_ui() -> None:
    html_path = Path("ui/index.html")
    assert html_path.is_file(), "ui/index.html is missing!"
    html = html_path.read_text(encoding="utf-8")
    required_tokens = [
        "gemini-4-neon",
        "gemini-4-hydrogen",
        "gemini-4-carbon",
        "gemini-helium",
        "gemini-4-neon-low",
        "gemini-4-neon-medium",
        "gemini-4-neon-high",
        "gemini-4-neon-xhigh",
        "gemini-4-hydrogen-low",
        "gemini-4-hydrogen-medium",
        "gemini-4-hydrogen-high",
        "gemini-4-hydrogen-xhigh",
        "gemini-4-carbon-low",
        "gemini-4-carbon-medium",
        "gemini-4-carbon-high",
        "::-ms-reveal",
        "api.get_status",
        "api.save_draft_settings",
        "api.switch_to_proxy",
        "api.switch_to_official",
        "api.capture_running_client",
        "api.add_custom_models",
        "api.sync_preset_models_from_github",
        "api.remove_custom_model",
        "api.set_language",
    ]
    for token in required_tokens:
        assert token in html, f"Missing token in ui/index.html: {token}"

    for removed in ("gemini-4-argon", "gemini-3.8-flash", "gemini-3.1-pro"):
        assert removed not in html, f"Removed model still present in ui/index.html: {removed}"

    print("UI & bridge sanity check passed.")


def check_exe() -> None:
    from PyInstaller.archive.readers import CArchiveReader

    exe = Path("dist/AntigravitySwitcher.exe")
    assert exe.is_file(), "dist/AntigravitySwitcher.exe was not generated!"
    print(f"Built {exe} ({exe.stat().st_size / (1024 * 1024):.2f} MB)")

    reader = CArchiveReader(str(exe))
    names = [k.replace("\\", "/") for k in reader.toc.keys()]
    for req in (
        "ui/index.html",
        "models.json",
        "ui/assets/idle.png",
        "ui/assets/proxy_mode.png",
        "ui/assets/official_mode.png",
        "ui/assets/error.png",
    ):
        assert req in names, f"Missing bundled asset: {req}"
        print(f"  [OK] {req}")

    raw = exe.read_bytes()
    assert b"requireAdministrator" in raw, "Missing requireAdministrator UAC manifest!"
    print("  [OK] UAC manifest verified")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CI verification checks.")
    parser.add_argument("--ui", action="store_true", help="Verify ui/index.html tokens.")
    parser.add_argument("--exe", action="store_true", help="Verify packaged dist/AntigravitySwitcher.exe.")
    args = parser.parse_args()

    if not args.ui and not args.exe:
        check_ui()
        check_exe()
        return
    if args.ui:
        check_ui()
    if args.exe:
        check_exe()


if __name__ == "__main__":
    main()
