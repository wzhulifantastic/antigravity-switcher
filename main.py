from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import psutil
import webview

try:
    import winreg
except ImportError:  # pragma: no cover - non-Windows fallback
    winreg = None  # type: ignore[assignment]

APP_TITLE = "Antigravity Switcher"
APP_DATA_DIR_NAME = "AntigravitySwitcher"
WINDOW_WIDTH = 720
WINDOW_HEIGHT = 460

ADMIN_CONFIG_DIR = Path(r"C:\ProgramData\Antigravity")
ADMIN_CONFIG_PATH = ADMIN_CONFIG_DIR / "admin_settings.json"
MICU_GATEWAY_URL = "https://www.micuapi.ai"
DEFAULT_MODEL = "gemini-4-neon"
PRESET_MODELS = [
    "gemini-4-neon",
    "gemini-4-hydrogen",
    "gemini-4-carbon",
    "gemini-3.1-pro",
]
PORTRAIT_NAMES = ("idle", "proxy_mode", "official_mode", "error")


def get_app_dir() -> Path:
    """Return the runtime directory (next to the exe when frozen, or main.py otherwise)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_resource_dir() -> Path:
    """Return the bundled resources directory (PyInstaller _MEIPASS or source dir)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return Path(__file__).resolve().parent


def get_default_state_path() -> Path:
    """Return the per-user state file path under %APPDATA% on Windows."""
    if os.name == "nt":
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            return (Path(appdata) / APP_DATA_DIR_NAME / "local_state.json").resolve()
        return (Path.home() / "AppData" / "Roaming" / APP_DATA_DIR_NAME / "local_state.json").resolve()

    xdg_config = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg_config) if xdg_config else (Path.home() / ".config")
    return (base / APP_DATA_DIR_NAME / "local_state.json").resolve()


def is_admin() -> bool:
    """Check whether the current Windows process has Administrator privileges."""
    if os.name != "nt":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def ensure_admin() -> None:
    """Re-launch the application with UAC elevation if not running as Administrator."""
    if os.name != "nt" or "--no-uac" in sys.argv or is_admin():
        return

    if getattr(sys, "frozen", False):
        executable = str(Path(sys.executable).resolve())
        params = subprocess.list2cmdline(sys.argv[1:])
    else:
        executable = str(Path(sys.executable).resolve())
        script_path = str(Path(sys.argv[0]).resolve())
        params = subprocess.list2cmdline([script_path, *sys.argv[1:]])

    cwd = str(get_app_dir())
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, cwd, 1)
    if ret <= 32:
        ctypes.windll.user32.MessageBoxW(
            None,
            "Antigravity Switcher 需要管理员权限才能读写 C:\\ProgramData\\Antigravity\\admin_settings.json。\n"
            "请在 UAC 弹窗中选择“是”以继续运行。",
            APP_TITLE,
            0x00000010,  # MB_ICONERROR
        )
        sys.exit(1)
    sys.exit(0)


class SwitcherAPI:
    """Bridge API exposed to the pywebview frontend via window.pywebview.api."""

    def __init__(
        self,
        admin_config_path: Path | None = None,
        local_state_path: Path | None = None,
        app_dir: Path | None = None,
        resource_dir: Path | None = None,
    ) -> None:
        self._app_dir = (app_dir or get_app_dir()).resolve()
        self._resource_dir = (resource_dir or get_resource_dir()).resolve()
        self._admin_config_path = (admin_config_path or ADMIN_CONFIG_PATH).resolve()
        self._local_state_path = (
            local_state_path or get_default_state_path()
        ).resolve()
        self._legacy_local_state_path = (self._app_dir / "local_state.json").resolve()

    # ------------------------------------------------------------------
    # Internal helpers (prefixed with _ so pywebview does not expose them)
    # ------------------------------------------------------------------

    def _read_json_file(self, path: Path) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        try:
            text = path.read_text(encoding="utf-8-sig")
            data = json.loads(text)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _write_json_utf8_no_bom(self, path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        path.write_text(serialized, encoding="utf-8", newline="\n")

    def _normalize_model(self, model: str | None) -> str:
        cleaned = str(model or "").strip()
        return cleaned if cleaned in PRESET_MODELS else DEFAULT_MODEL

    def _get_admin_mode_info(self) -> tuple[bool, dict[str, Any] | None]:
        admin_data = self._read_json_file(self._admin_config_path)
        gateway = admin_data.get("gateway") if isinstance(admin_data, dict) else None
        is_proxy = isinstance(gateway, dict) and gateway.get("enabled") is True
        return is_proxy, admin_data

    def _load_local_state(self) -> dict[str, str]:
        raw = self._read_json_file(self._local_state_path)
        migrated_from_legacy = False
        if raw is None and self._legacy_local_state_path != self._local_state_path:
            legacy = self._read_json_file(self._legacy_local_state_path)
            if legacy is not None:
                raw = legacy
                migrated_from_legacy = True
        raw = raw or {}
        state = {
            "api_key": str(raw.get("api_key") or "").strip(),
            "default_model": self._normalize_model(raw.get("default_model")),
            "antigravity_exe_path": str(raw.get("antigravity_exe_path") or "").strip(),
        }
        if migrated_from_legacy:
            try:
                self._write_json_utf8_no_bom(self._local_state_path, state)
            except OSError:
                pass
        return state

    def _save_local_state(
        self,
        *,
        api_key: str | None = None,
        default_model: str | None = None,
        antigravity_exe_path: str | None = None,
    ) -> dict[str, str]:
        state = self._load_local_state()
        if api_key is not None:
            state["api_key"] = api_key.strip()
        if default_model is not None:
            state["default_model"] = self._normalize_model(default_model)
        if antigravity_exe_path is not None:
            state["antigravity_exe_path"] = antigravity_exe_path.strip()
        self._write_json_utf8_no_bom(self._local_state_path, state)
        return state

    def _resolve_portrait_data_uris(self) -> dict[str, str]:
        """Load portrait PNGs from external ui/assets first, then bundled ui/assets."""
        assets: dict[str, str] = {}
        search_dirs = [self._app_dir / "ui" / "assets"]
        bundled_dir = self._resource_dir / "ui" / "assets"
        if bundled_dir != search_dirs[0]:
            search_dirs.append(bundled_dir)

        for name in PORTRAIT_NAMES:
            data_uri = ""
            for directory in search_dirs:
                candidate = directory / f"{name}.png"
                if candidate.is_file() and candidate.stat().st_size > 0:
                    try:
                        encoded = base64.b64encode(candidate.read_bytes()).decode("ascii")
                        data_uri = f"data:image/png;base64,{encoded}"
                        break
                    except Exception:
                        continue
            assets[name] = data_uri
        return assets

    def _get_excluded_pids_and_exe(self) -> tuple[set[int], str | None]:
        excluded: set[int] = {os.getpid()}
        try:
            current = psutil.Process(os.getpid())
            for parent in current.parents():
                excluded.add(parent.pid)
        except Exception:
            pass

        own_exe: str | None = None
        if getattr(sys, "frozen", False):
            try:
                own_exe = str(Path(sys.executable).resolve()).lower()
            except Exception:
                own_exe = sys.executable.lower()
        return excluded, own_exe

    def _select_primary_exe(self, exe_candidates: list[str]) -> str:
        valid_paths: list[str] = []
        seen: set[str] = set()
        for raw in exe_candidates:
            if not raw:
                continue
            norm = raw.lower()
            if norm in seen:
                continue
            seen.add(norm)
            valid_paths.append(raw)

        for path_str in valid_paths:
            if Path(path_str).name.lower() == "antigravity.exe":
                return path_str

        for path_str in valid_paths:
            name = Path(path_str).name.lower()
            if name.startswith("antigravity") and name.endswith(".exe") and "switcher" not in name:
                return path_str

        return valid_paths[0] if valid_paths else ""

    def _is_valid_antigravity_exe(self, path_str: str) -> bool:
        if not path_str:
            return False
        cleaned = os.path.expandvars(path_str.strip().strip('"').strip("'"))
        if not cleaned or not cleaned.lower().endswith(".exe"):
            return False
        try:
            candidate = Path(cleaned)
            if not candidate.is_file():
                return False
            resolved = str(candidate.resolve()).lower()
        except OSError:
            return False

        name_lower = Path(resolved).name.lower()
        if any(bad in name_lower for bad in ("switcher", "unins", "uninstall", "setup", "installer", "update.exe")):
            return False

        _, own_exe = self._get_excluded_pids_and_exe()
        if own_exe and resolved == own_exe:
            return False
        return True

    def _extract_exe_candidates_from_str(self, raw: str) -> list[str]:
        """Parse registry command lines, icon strings, or install directories into exe paths."""
        text = os.path.expandvars(str(raw or "").strip())
        if not text:
            return []

        candidates: list[str] = []
        for match in re.findall(r'"([^"]+?\.exe)"', text, flags=re.IGNORECASE):
            candidates.append(match)
        for match in re.findall(r'([A-Za-z]:\\[^,"\r\n]+?\.exe)', text, flags=re.IGNORECASE):
            candidates.append(match)

        cleaned = text.strip('"').strip("'").split(",")[0].strip()
        if cleaned.lower().endswith(".exe"):
            candidates.append(cleaned)
        else:
            try:
                loc = Path(cleaned)
                if loc.is_dir():
                    candidates.append(str(loc / "Antigravity.exe"))
            except OSError:
                pass
        return candidates

    def _find_exe_in_dir(self, directory: Path, max_depth: int = 2) -> str:
        """Look for Antigravity.exe inside a folder with a strict bounded depth."""
        try:
            if not directory.is_dir():
                return ""
        except OSError:
            return ""

        direct = directory / "Antigravity.exe"
        if self._is_valid_antigravity_exe(str(direct)):
            return str(direct.resolve())

        if max_depth <= 0:
            return ""

        skip_dirs = {
            "node_modules", ".git", "resources", "locales", "__pycache__",
            "cache", "logs", "crashpad", "swiftshader", "$recycle.bin",
            "system volume information", "windows",
        }
        queue: list[tuple[Path, int]] = [(directory, 0)]
        fallback_hits: list[str] = []

        while queue:
            current_dir, depth = queue.pop(0)
            try:
                entries = list(current_dir.iterdir())
            except OSError:
                continue

            for entry in entries:
                try:
                    if entry.is_file():
                        ename = entry.name.lower()
                        if ename == "antigravity.exe" and self._is_valid_antigravity_exe(str(entry)):
                            return str(entry.resolve())
                        if "antigravity" in ename and ename.endswith(".exe") and self._is_valid_antigravity_exe(str(entry)):
                            fallback_hits.append(str(entry.resolve()))
                    elif entry.is_dir() and depth < max_depth:
                        if entry.name.lower() not in skip_dirs:
                            queue.append((entry, depth + 1))
                except OSError:
                    continue

        return self._select_primary_exe(fallback_hits)

    def _search_registry_for_antigravity(self) -> str:
        """Query Windows Uninstall, App Paths, URL protocol, and vendor registry keys."""
        if os.name != "nt" or winreg is None:
            return ""

        hives = [winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE]

        # 1. App Paths
        for hive in hives:
            for exe_name in ("Antigravity.exe", "antigravity.exe"):
                sub = rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
                try:
                    with winreg.OpenKey(hive, sub) as key:
                        for val_name in ("", "Path"):
                            try:
                                val, _ = winreg.QueryValueEx(key, val_name)
                                for cand in self._extract_exe_candidates_from_str(str(val)):
                                    if self._is_valid_antigravity_exe(cand):
                                        return str(Path(cand).resolve())
                            except OSError:
                                pass
                except OSError:
                    pass

        # 2. Protocol & File Association Classes
        class_subkeys = [
            r"Software\Classes\antigravity\shell\open\command",
            r"Software\Classes\Applications\Antigravity.exe\shell\open\command",
        ]
        for hive in hives:
            for sub in class_subkeys:
                try:
                    with winreg.OpenKey(hive, sub) as key:
                        val, _ = winreg.QueryValueEx(key, "")
                        for cand in self._extract_exe_candidates_from_str(str(val)):
                            if self._is_valid_antigravity_exe(cand):
                                return str(Path(cand).resolve())
                except OSError:
                    pass

        # 3. Uninstall Software Library (HKCU + HKLM + WOW6432Node)
        uninstall_paths = [
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
            r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        ]
        for hive in hives:
            for sub in uninstall_paths:
                try:
                    with winreg.OpenKey(hive, sub) as root_key:
                        sub_count = winreg.QueryInfoKey(root_key)[0]
                        for idx in range(sub_count):
                            try:
                                key_name = winreg.EnumKey(root_key, idx)
                                with winreg.OpenKey(root_key, key_name) as app_key:
                                    info: dict[str, str] = {}
                                    for field in ("DisplayName", "InstallLocation", "DisplayIcon", "UninstallString"):
                                        try:
                                            info[field] = str(winreg.QueryValueEx(app_key, field)[0])
                                        except OSError:
                                            pass
                                    joined = " ".join([key_name, *info.values()]).lower()
                                    if "antigravity" not in joined or "switcher" in joined:
                                        continue
                                    for field in ("DisplayIcon", "InstallLocation", "UninstallString"):
                                        for cand in self._extract_exe_candidates_from_str(info.get(field, "")):
                                            if self._is_valid_antigravity_exe(cand):
                                                return str(Path(cand).resolve())
                                        loc = info.get("InstallLocation", "").strip('"').strip()
                                        if loc:
                                            hit = self._find_exe_in_dir(Path(os.path.expandvars(loc)), max_depth=1)
                                            if hit:
                                                return hit
                            except OSError:
                                continue
                except OSError:
                    pass

        # 4. Direct vendor software keys
        for hive in hives:
            for sub in (r"Software\Antigravity", r"Software\Google\Antigravity"):
                try:
                    with winreg.OpenKey(hive, sub) as key:
                        for field in ("", "InstallPath", "InstallLocation", "ExePath", "Path"):
                            try:
                                val = str(winreg.QueryValueEx(key, field)[0])
                                for cand in self._extract_exe_candidates_from_str(val):
                                    if self._is_valid_antigravity_exe(cand):
                                        return str(Path(cand).resolve())
                            except OSError:
                                pass
                except OSError:
                    pass

        return ""

    def _search_path_shims_for_antigravity(self) -> str:
        """Check PATH entries and CLI shims (e.g., .../Antigravity/bin/antigravity.cmd)."""
        for cmd in ("Antigravity.exe", "antigravity.exe", "antigravity"):
            found = shutil.which(cmd)
            if not found:
                continue
            p = Path(found)
            if self._is_valid_antigravity_exe(str(p)):
                return str(p.resolve())
            for parent in (p.parent, p.parent.parent):
                hit = self._find_exe_in_dir(parent, max_depth=1)
                if hit:
                    return hit
        return ""

    def _resolve_lnk_targets(self, lnk_files: list[Path]) -> list[str]:
        """Resolve Windows .lnk shortcut target paths via WScript.Shell or binary fallback."""
        if not lnk_files:
            return []

        targets: list[str] = []
        if os.name == "nt":
            try:
                escaped_paths = ",".join(f"'{str(p).replace(chr(39), chr(39)*2)}'" for p in lnk_files[:10])
                ps_cmd = (
                    "$sh = New-Object -ComObject WScript.Shell; "
                    f"foreach ($p in @({escaped_paths})) {{ "
                    "try { $s = $sh.CreateShortcut($p); if ($s.TargetPath) { Write-Output $s.TargetPath } } catch {} }"
                )
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    capture_output=True,
                    text=True,
                    timeout=4,
                    creationflags=creationflags,
                )
                if proc.returncode == 0 and proc.stdout:
                    for line in proc.stdout.splitlines():
                        line = line.strip()
                        if line:
                            targets.append(line)
            except Exception:
                pass

        # Fallback: extract ASCII / UTF-16LE .exe paths directly from .lnk bytes
        if not targets:
            for lnk in lnk_files[:10]:
                try:
                    raw = lnk.read_bytes()
                    for decoded in (
                        raw.decode("utf-16-le", errors="ignore"),
                        raw.decode("latin-1", errors="ignore"),
                    ):
                        for match in re.findall(r'[A-Za-z]:\\[^\x00-\x1f"*?<>|]+?\.exe', decoded, flags=re.IGNORECASE):
                            targets.append(match)
                except OSError:
                    continue

        return targets

    def _search_shortcuts_for_antigravity(self) -> str:
        """Scan Start Menu, Desktop, and pinned Taskbar for Antigravity shortcuts."""
        shortcut_roots = [
            Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs",
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
            Path(os.environ.get("USERPROFILE", "")) / "Desktop",
            Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop",
            Path(os.environ.get("APPDATA", "")) / r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar",
        ]

        matched_lnks: list[Path] = []
        for root in shortcut_roots:
            if not str(root) or str(root).startswith("\\"):
                continue
            try:
                if not root.is_dir():
                    continue
                for dirpath, _, filenames in os.walk(root):
                    rel_depth = len(Path(dirpath).relative_to(root).parts)
                    if rel_depth > 2:
                        continue
                    for fname in filenames:
                        if fname.lower().endswith(".lnk") and "antigravity" in fname.lower() and "switcher" not in fname.lower():
                            matched_lnks.append(Path(dirpath) / fname)
            except OSError:
                continue

        for target in self._resolve_lnk_targets(matched_lnks):
            if self._is_valid_antigravity_exe(target):
                return str(Path(target).resolve())
        return ""

    def _search_common_dirs_for_antigravity(self) -> str:
        """Search common Windows install paths, package managers, and software folders across drives."""
        local_app = Path(os.environ.get("LOCALAPPDATA", "")) if os.environ.get("LOCALAPPDATA") else None
        user_profile = Path(os.environ.get("USERPROFILE", "")) if os.environ.get("USERPROFILE") else None
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        prog_files_x86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        prog_data = Path(os.environ.get("ProgramData", r"C:\ProgramData"))

        direct_dirs: list[Path] = []
        if local_app:
            direct_dirs.extend([
                local_app / "Programs" / "antigravity",
                local_app / "Programs" / "Google" / "Antigravity",
                local_app / "antigravity",
                local_app / "Google" / "Antigravity",
            ])
        direct_dirs.extend([
            prog_files / "Antigravity",
            prog_files / "Google" / "Antigravity",
            prog_files_x86 / "Antigravity",
            prog_files_x86 / "Google" / "Antigravity",
        ])
        if user_profile:
            direct_dirs.append(user_profile / "scoop" / "apps" / "antigravity" / "current")

        for folder in direct_dirs:
            hit = self._find_exe_in_dir(folder, max_depth=2)
            if hit:
                return hit

        # Package manager libraries (WinGet, Chocolatey) & parent app directories
        library_roots: list[Path] = [prog_files, prog_files_x86, prog_data / "chocolatey" / "lib"]
        if local_app:
            library_roots.extend([local_app / "Programs", local_app / "Microsoft" / "WinGet" / "Packages"])
        if user_profile:
            library_roots.append(user_profile / "scoop" / "apps")

        # Software library roots across all mounted fixed drives (C:\, D:\, E:\, ...)
        drive_roots: list[Path] = []
        try:
            for part in psutil.disk_partitions(all=False):
                opts = (part.opts or "").lower()
                if "cdrom" in opts:
                    continue
                if part.mountpoint:
                    drive_roots.append(Path(part.mountpoint))
        except Exception:
            drive_roots.append(Path("C:\\"))

        software_subfolders = (
            "", "Program Files", "Program Files (x86)", "Programs",
            "Software", "Soft", "Apps", "App", "Tools", "Dev", "IDE", "Google",
            "软件", "绿色软件", "开发工具",
        )
        for drv in drive_roots:
            for sub in software_subfolders:
                base = drv / sub if sub else drv
                library_roots.append(base)

        seen_roots: set[str] = set()
        for root in library_roots:
            try:
                norm_root = str(root).lower()
                if norm_root in seen_roots or not root.is_dir():
                    continue
                seen_roots.add(norm_root)
                for child in root.iterdir():
                    if not child.is_dir():
                        continue
                    cname = child.name.lower()
                    if "antigravity" in cname and "switcher" not in cname:
                        hit = self._find_exe_in_dir(child, max_depth=2)
                        if hit:
                            return hit
                    elif cname == "google":
                        hit = self._find_exe_in_dir(child / "Antigravity", max_depth=2)
                        if hit:
                            return hit
            except OSError:
                continue

        return ""

    def _discover_antigravity_exe(self) -> tuple[str, str]:
        """Find Antigravity.exe from cache, registry, PATH, shortcuts, or common directories."""
        cached = self._load_local_state().get("antigravity_exe_path", "")
        if self._is_valid_antigravity_exe(cached):
            return str(Path(cached).resolve()), "cache"

        search_steps = (
            ("registry", self._search_registry_for_antigravity),
            ("path", self._search_path_shims_for_antigravity),
            ("shortcut", self._search_shortcuts_for_antigravity),
            ("common_dirs", self._search_common_dirs_for_antigravity),
        )
        for source, finder in search_steps:
            try:
                found = finder()
            except Exception:
                found = ""
            if found and self._is_valid_antigravity_exe(found):
                resolved = str(Path(found).resolve())
                self._save_local_state(antigravity_exe_path=resolved)
                return resolved, source

        return "", ""

    def _scan_running_antigravity(self) -> tuple[list[psutil.Process], list[str]]:
        excluded_pids, own_exe = self._get_excluded_pids_and_exe()
        targets: list[psutil.Process] = []
        exe_candidates: list[str] = []

        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                pid = proc.info.get("pid")
                name = (proc.info.get("name") or "").strip()
                exe = (proc.info.get("exe") or "").strip()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

            if pid in excluded_pids:
                continue
            name_lower = name.lower()
            if "antigravity" not in name_lower or "switcher" in name_lower:
                continue
            if own_exe and exe and exe.lower() == own_exe:
                continue

            targets.append(proc)
            if exe:
                exe_candidates.append(exe)

        return targets, exe_candidates

    def _launch_unelevated_windows(self, launch_exe: str) -> bool:
        """Launch an executable with the desktop Explorer's medium-integrity (non-admin) token."""
        if os.name != "nt":
            return False

        from ctypes import wintypes

        PROCESS_QUERY_INFORMATION = 0x0400
        TOKEN_ASSIGN_PRIMARY = 0x0001
        TOKEN_DUPLICATE = 0x0002
        TOKEN_QUERY = 0x0008
        TOKEN_ADJUST_DEFAULT = 0x0080
        TOKEN_ADJUST_SESSIONID = 0x0100
        TOKEN_PRIMARY_ACCESS = (
            TOKEN_ASSIGN_PRIMARY
            | TOKEN_DUPLICATE
            | TOKEN_QUERY
            | TOKEN_ADJUST_DEFAULT
            | TOKEN_ADJUST_SESSIONID
        )
        SECURITY_IMPERSONATION = 2
        TOKEN_PRIMARY = 1
        STARTF_USESHOWWINDOW = 0x00000001
        SW_SHOWNORMAL = 1
        CREATE_UNICODE_ENVIRONMENT = 0x00000400
        CREATE_NEW_PROCESS_GROUP = 0x00000200

        class STARTUPINFOW(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("lpReserved", wintypes.LPWSTR),
                ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR),
                ("dwX", wintypes.DWORD),
                ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD),
                ("dwYSize", wintypes.DWORD),
                ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD),
                ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD),
                ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE),
                ("hStdError", wintypes.HANDLE),
            ]

        class PROCESS_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("hProcess", wintypes.HANDLE),
                ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD),
            ]

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        userenv = ctypes.WinDLL("userenv", use_last_error=True)

        user32.GetShellWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.DuplicateTokenEx.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.DuplicateTokenEx.restype = wintypes.BOOL
        advapi32.CreateProcessWithTokenW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPWSTR,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.POINTER(STARTUPINFOW),
            ctypes.POINTER(PROCESS_INFORMATION),
        ]
        advapi32.CreateProcessWithTokenW.restype = wintypes.BOOL

        userenv.CreateEnvironmentBlock.argtypes = [
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.HANDLE,
            wintypes.BOOL,
        ]
        userenv.CreateEnvironmentBlock.restype = wintypes.BOOL
        userenv.DestroyEnvironmentBlock.argtypes = [ctypes.c_void_p]
        userenv.DestroyEnvironmentBlock.restype = wintypes.BOOL

        h_shell_proc = None
        h_shell_token = None
        h_primary_token = None
        env_block = ctypes.c_void_p()
        has_env = False
        pi = PROCESS_INFORMATION()

        try:
            shell_hwnd = user32.GetShellWindow()
            if not shell_hwnd:
                return False

            shell_pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(shell_hwnd, ctypes.byref(shell_pid))
            if not shell_pid.value:
                return False

            h_shell_proc = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, shell_pid.value)
            if not h_shell_proc:
                return False

            shell_token = wintypes.HANDLE()
            if not advapi32.OpenProcessToken(h_shell_proc, TOKEN_DUPLICATE, ctypes.byref(shell_token)):
                return False
            h_shell_token = shell_token

            primary_token = wintypes.HANDLE()
            if not advapi32.DuplicateTokenEx(
                h_shell_token,
                TOKEN_PRIMARY_ACCESS,
                None,
                SECURITY_IMPERSONATION,
                TOKEN_PRIMARY,
                ctypes.byref(primary_token),
            ):
                return False
            h_primary_token = primary_token

            creation_flags = CREATE_NEW_PROCESS_GROUP
            if userenv.CreateEnvironmentBlock(ctypes.byref(env_block), h_primary_token, False):
                has_env = True
                creation_flags |= CREATE_UNICODE_ENVIRONMENT

            si = STARTUPINFOW()
            si.cb = ctypes.sizeof(si)
            si.dwFlags = STARTF_USESHOWWINDOW
            si.wShowWindow = SW_SHOWNORMAL

            cmd_buf = ctypes.create_unicode_buffer(f'"{launch_exe}"')
            cwd = str(Path(launch_exe).parent)
            ok = advapi32.CreateProcessWithTokenW(
                h_primary_token,
                0,
                launch_exe,
                cmd_buf,
                creation_flags,
                env_block if has_env else None,
                cwd,
                ctypes.byref(si),
                ctypes.byref(pi),
            )
            return bool(ok)
        except Exception:
            return False
        finally:
            if has_env and env_block:
                userenv.DestroyEnvironmentBlock(env_block)
            for handle in (pi.hThread, pi.hProcess, h_primary_token, h_shell_token, h_shell_proc):
                if handle:
                    kernel32.CloseHandle(handle)

    def _launch_antigravity(self, launch_exe: str) -> None:
        if os.name == "nt" and is_admin():
            if self._launch_unelevated_windows(launch_exe):
                return

        creationflags = 0
        if os.name == "nt":
            creationflags = (
                getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            )

        subprocess.Popen(
            [launch_exe],
            cwd=str(Path(launch_exe).parent),
            creationflags=creationflags,
            close_fds=True,
        )

    def _restart_antigravity_if_running(self) -> dict[str, Any]:
        targets, exe_candidates = self._scan_running_antigravity()

        # Case 1: Client is NOT running -> auto-discover and launch it automatically
        if not targets:
            launch_exe, source = self._discover_antigravity_exe()
            if launch_exe and self._is_valid_antigravity_exe(launch_exe):
                self._launch_antigravity(launch_exe)
                return {
                    "client_running": False,
                    "restarted": False,
                    "launched": True,
                    "need_manual_locate": False,
                    "exe_path": launch_exe,
                    "discovered_source": source,
                    "message": "配置已生效，检测到客户端未运行，已为你自动打开 Antigravity~",
                }
            return {
                "client_running": False,
                "restarted": False,
                "launched": False,
                "need_manual_locate": True,
                "exe_path": "",
                "discovered_source": "",
                "message": "配置已生效，但未搜寻到 Antigravity 安装路径，请手动打开一次客户端，程序会自动记住它的位置~",
            }

        # Case 2: Client IS running -> record path, terminate, wait 1s, and relaunch
        launch_exe = self._select_primary_exe(exe_candidates)
        if self._is_valid_antigravity_exe(launch_exe):
            launch_exe = str(Path(launch_exe).resolve())
            self._save_local_state(antigravity_exe_path=launch_exe)
        else:
            launch_exe, _ = self._discover_antigravity_exe()

        for proc in targets:
            try:
                proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        try:
            psutil.wait_procs(targets, timeout=3)
        except Exception:
            pass

        time.sleep(1)

        if not self._is_valid_antigravity_exe(launch_exe):
            return {
                "client_running": True,
                "restarted": False,
                "launched": False,
                "need_manual_locate": True,
                "exe_path": launch_exe,
                "discovered_source": "",
                "message": "配置已生效并关闭旧进程，但未能定位 Antigravity 可执行文件，请手动打开一次，程序会自动记住位置",
            }

        self._launch_antigravity(launch_exe)
        return {
            "client_running": True,
            "restarted": True,
            "launched": False,
            "need_manual_locate": False,
            "exe_path": launch_exe,
            "discovered_source": "process",
            "message": "配置已生效，Antigravity 正在重启~",
        }

    # ------------------------------------------------------------------
    # Public API exposed to frontend JS
    # ------------------------------------------------------------------

    def capture_running_client(self) -> dict[str, Any]:
        """Opportunistically capture and save Antigravity.exe path if the client is running."""
        _, exe_candidates = self._scan_running_antigravity()
        primary = self._select_primary_exe(exe_candidates)
        if self._is_valid_antigravity_exe(primary):
            resolved = str(Path(primary).resolve())
            self._save_local_state(antigravity_exe_path=resolved)
            return {
                "ok": True,
                "captured": True,
                "exe_path": resolved,
            }

        cached = self._load_local_state().get("antigravity_exe_path", "")
        valid_cached = str(Path(cached).resolve()) if self._is_valid_antigravity_exe(cached) else ""
        return {
            "ok": True,
            "captured": False,
            "exe_path": valid_cached,
        }

    def save_draft_settings(self, api_key: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
        """Persist API key and model selection to local_state.json without touching IDE or admin config."""
        try:
            saved = self._save_local_state(
                api_key=str(api_key or "").strip(),
                default_model=self._normalize_model(model),
            )
        except Exception as exc:
            return {"ok": False, "error": f"保存本地草稿失败：{exc}"}
        return {
            "ok": True,
            "api_key": saved["api_key"],
            "default_model": saved["default_model"],
        }

    def get_status(self) -> dict[str, Any]:
        """Return current mode, saved settings, preset models, and resolved portrait URIs."""
        is_proxy, admin_data = self._get_admin_mode_info()
        gateway = admin_data.get("gateway") if isinstance(admin_data, dict) else None
        models_cfg = admin_data.get("models") if isinstance(admin_data, dict) else None
        mode = "proxy" if is_proxy else "official"

        state = self._load_local_state()
        api_key = state["api_key"]
        default_model = state["default_model"]
        exe_path = state["antigravity_exe_path"]

        # Opportunistically record running client path if not yet known or stale
        if not self._is_valid_antigravity_exe(exe_path):
            cap = self.capture_running_client()
            if cap.get("captured") and cap.get("exe_path"):
                exe_path = cap["exe_path"]
            elif not cap.get("exe_path"):
                exe_path = ""

        if not api_key and isinstance(gateway, dict) and gateway.get("apiKey"):
            api_key = str(gateway.get("apiKey")).strip()
        if (
            default_model == DEFAULT_MODEL
            and isinstance(models_cfg, dict)
            and models_cfg.get("defaultModelId")
        ):
            default_model = self._normalize_model(models_cfg.get("defaultModelId"))

        return {
            "ok": True,
            "mode": mode,
            "api_key": api_key,
            "default_model": default_model,
            "antigravity_exe_path": exe_path,
            "admin_config_exists": self._admin_config_path.is_file(),
            "preset_models": PRESET_MODELS,
            "assets": self._resolve_portrait_data_uris(),
        }

    def switch_to_proxy(self, api_key: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
        """Enable Micu API proxy mode, persist state, and restart or launch Antigravity when needed."""
        cleaned_key = str(api_key or "").strip()
        if not cleaned_key:
            return {
                "ok": False,
                "error": "请先填写米醋 API Key 再切换中转模式！",
            }

        cleaned_model = self._normalize_model(model)

        try:
            self._save_local_state(api_key=cleaned_key, default_model=cleaned_model)

            is_proxy, admin_data = self._get_admin_mode_info()
            gateway = admin_data.get("gateway") if isinstance(admin_data, dict) else {}
            models_cfg = admin_data.get("models") if isinstance(admin_data, dict) else {}
            config_matches = (
                is_proxy
                and isinstance(gateway, dict)
                and gateway.get("url") == MICU_GATEWAY_URL
                and gateway.get("apiKey") == cleaned_key
                and gateway.get("wireProtocol") == "genai"
                and isinstance(models_cfg, dict)
                and models_cfg.get("defaultModelId") == cleaned_model
            )

            targets, exe_candidates = self._scan_running_antigravity()
            if config_matches and targets:
                primary = self._select_primary_exe(exe_candidates)
                if self._is_valid_antigravity_exe(primary):
                    resolved = str(Path(primary).resolve())
                    self._save_local_state(antigravity_exe_path=resolved)
                else:
                    resolved = self._load_local_state().get("antigravity_exe_path", "")
                return {
                    "ok": True,
                    "mode": "proxy",
                    "api_key": cleaned_key,
                    "default_model": cleaned_model,
                    "already_active": True,
                    "client_running": True,
                    "restarted": False,
                    "launched": False,
                    "need_manual_locate": False,
                    "exe_path": resolved,
                    "message": "不好意思，现在已经是米醋中转模式且客户端已经打开了喵~ 配置也没有变化，不用重启哦！",
                }

            config_payload = {
                "gateway": {
                    "enabled": True,
                    "url": MICU_GATEWAY_URL,
                    "apiKey": cleaned_key,
                    "wireProtocol": "genai",
                },
                "models": {
                    "defaultModelId": cleaned_model,
                },
            }
            self._write_json_utf8_no_bom(self._admin_config_path, config_payload)
            restart_result = self._restart_antigravity_if_running()
            restart_result.setdefault("already_active", False)
        except PermissionError:
            return {
                "ok": False,
                "error": "权限不足：无法写入 C:\\ProgramData\\Antigravity\\admin_settings.json，请以管理员身份运行。",
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"切换米醋模式失败：{exc}",
            }

        return {
            "ok": True,
            "mode": "proxy",
            "api_key": cleaned_key,
            "default_model": cleaned_model,
            **restart_result,
        }

    def switch_to_official(self) -> dict[str, Any]:
        """Restore Google official mode or launch official client if closed without needless restart."""
        try:
            is_proxy, _ = self._get_admin_mode_info()
            targets, exe_candidates = self._scan_running_antigravity()

            if not is_proxy and targets:
                primary = self._select_primary_exe(exe_candidates)
                if self._is_valid_antigravity_exe(primary):
                    resolved = str(Path(primary).resolve())
                    self._save_local_state(antigravity_exe_path=resolved)
                else:
                    resolved = self._load_local_state().get("antigravity_exe_path", "")
                return {
                    "ok": True,
                    "mode": "official",
                    "already_active": True,
                    "client_running": True,
                    "restarted": False,
                    "launched": False,
                    "need_manual_locate": False,
                    "exe_path": resolved,
                    "message": "不好意思，现在已经是 Google 官方直连模式且客户端已经打开了喵~ 不用重启哦！",
                }

            if is_proxy:
                if self._admin_config_path.exists():
                    self._admin_config_path.unlink()

                parent_dir = self._admin_config_path.parent
                if parent_dir.is_dir():
                    try:
                        if not any(parent_dir.iterdir()):
                            parent_dir.rmdir()
                    except OSError:
                        # Directory may still hold unrelated files or be locked; safe to ignore.
                        pass

            restart_result = self._restart_antigravity_if_running()
            restart_result["already_active"] = not is_proxy
        except PermissionError:
            return {
                "ok": False,
                "error": "权限不足：无法删除 admin_settings.json，请以管理员身份运行。",
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": f"切回官方模式失败：{exc}",
            }

        return {
            "ok": True,
            "mode": "official",
            **restart_result,
        }


def main() -> None:
    ensure_admin()

    api = SwitcherAPI()
    index_path = get_resource_dir() / "ui" / "index.html"
    if not index_path.is_file():
        raise FileNotFoundError(f"前端界面文件不存在: {index_path}")

    webview.create_window(
        APP_TITLE,
        url=index_path.as_uri(),
        js_api=api,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        resizable=False,
        text_select=False,
    )
    webview.start(debug=False)


if __name__ == "__main__":
    main()
