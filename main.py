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
import urllib.error
import urllib.parse
import urllib.request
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
WINDOW_WIDTH = 780
WINDOW_HEIGHT = 500

ADMIN_CONFIG_DIR = Path(r"C:\ProgramData\Antigravity")
ADMIN_CONFIG_PATH = ADMIN_CONFIG_DIR / "admin_settings.json"
MICU_GATEWAY_URL = "https://www.micuapi.ai"
DEFAULT_MODEL = "gemini-4-neon"
EFFORT_SUFFIXES = ("low", "medium", "high", "xhigh")
MODEL_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
BASE_PRESET_MODELS = [
    "gemini-4-neon",
    "gemini-4-hydrogen",
    "gemini-4-carbon",
    "gemini-helium",
]
MICU_MODEL_LIST = [
    {"modelId": "gemini-4-neon-low"},
    {"modelId": "gemini-4-neon-medium"},
    {"modelId": "gemini-4-neon-high"},
    {"modelId": "gemini-4-neon-xhigh"},
    {"modelId": "gemini-4-hydrogen-low"},
    {"modelId": "gemini-4-hydrogen-medium"},
    {"modelId": "gemini-4-hydrogen-high"},
    {"modelId": "gemini-4-hydrogen-xhigh"},
    {"modelId": "gemini-4-carbon-low"},
    {"modelId": "gemini-4-carbon-medium"},
    {"modelId": "gemini-4-carbon-high"},
    {"modelId": "gemini-helium"},
]
PRESET_MODELS = list(
    dict.fromkeys([*BASE_PRESET_MODELS, *(item["modelId"] for item in MICU_MODEL_LIST)])
)
PORTRAIT_NAMES = ("idle", "proxy_mode", "official_mode", "error")
SUPPORTED_LANGUAGES = ("zh-CN", "en")
DEFAULT_LANGUAGE = "zh-CN"

BACKEND_MESSAGES: dict[str, dict[str, str]] = {
    "zh-CN": {
        "invalid_json": "响应不是有效的 JSON",
        "network_failed": "网络连接失败",
        "api_key_invalid_401": "API Key 无效或已过期 (401)，请检查米醋 API Key 后重试。",
        "model_not_found": "模型不存在 ({status})",
        "launched_auto": "配置已生效，检测到客户端未运行，已为你自动打开 Antigravity~",
        "manual_locate_not_running": "配置已生效，但未搜寻到 Antigravity 安装路径，请手动打开一次客户端，程序会自动记住它的位置~",
        "manual_locate_after_kill": "配置已生效并关闭旧进程，但未能定位 Antigravity 可执行文件，请手动打开一次，程序会自动记住位置",
        "restarting": "配置已生效，Antigravity 正在重启~",
        "save_draft_failed": "保存本地草稿失败：{exc}",
        "models_empty": "请输入至少一个有效的模型名称（支持换行或逗号分隔多个）。",
        "models_invalid_format": "输入的模型名称格式无效：{invalid}",
        "models_already_in_list": "这些模型已经在总列表里了，无需重复添加~",
        "models_force_added": "已将 {count} 个自定义模型加入总列表，点击「更新并应用」即可同步到 Antigravity~",
        "models_need_key": "请先填写米醋 API Key 再测试模型连通性（或点击下方按钮直接加入）。",
        "models_blocked_403": "米醋 vip_3_anti 策略拒绝了外部探测 (403)。若已在模型广场确认可用，可点「仍加入总列表」直接添加。",
        "models_not_in_catalog": "远端可用模型清单中未找到该模型",
        "models_unreachable_generic": "无法连通",
        "part_added": "已连通并自动加入 {count} 个模型",
        "part_exists": "{count} 个已在列表中",
        "part_unreachable": "{count} 个未连通",
        "part_invalid": "{count} 个格式无效",
        "part_sep": "，",
        "part_end": "。",
        "sync_need_key": "请先填写米醋 API Key 再从网关拉取模型列表！",
        "sync_unauth_401": "API Key 无效或已过期 (401)，无法拉取模型列表。",
        "sync_blocked_403": "米醋 vip_3_anti 限制了外部脚本直接拉取模型目录 (403)，请在上方手动填写模型名后直接加入。",
        "sync_unavailable": "暂未拉取到远端模型目录（{err}），请在上方手动填写添加。",
        "endpoint_unavailable": "接口不可用",
        "sync_added": "已从网关同步并新增 {count} 个模型：{models}",
        "sync_up_to_date": "远端共检测到 {count} 个模型，当前总列表已全部包含~",
        "proxy_need_key": "请先填写米醋 API Key 再切换中转模式！",
        "proxy_already_active": "不好意思，现在已经是米醋中转模式且客户端已经打开了喵~ 配置也没有变化，不用重启哦！",
        "proxy_permission_denied": "权限不足：无法写入 C:\\ProgramData\\Antigravity\\admin_settings.json，请以管理员身份运行。",
        "proxy_switch_failed": "切换米醋模式失败：{exc}",
        "official_already_active": "不好意思，现在已经是 Google 官方直连模式且客户端已经打开了喵~ 不用重启哦！",
        "official_permission_denied": "权限不足：无法删除 admin_settings.json，请以管理员身份运行。",
        "official_switch_failed": "切回官方模式失败：{exc}",
    },
    "en": {
        "invalid_json": "Response is not valid JSON",
        "network_failed": "Network connection failed",
        "api_key_invalid_401": "API Key is invalid or expired (401). Please check your Micu API Key and try again.",
        "model_not_found": "Model not found ({status})",
        "launched_auto": "Settings applied. Antigravity was not running and has been launched automatically~",
        "manual_locate_not_running": "Settings applied, but Antigravity's install path was not found. Please launch it once manually so we can remember its path~",
        "manual_locate_after_kill": "Settings applied and old process closed, but Antigravity.exe could not be located. Please open it once manually to save its location.",
        "restarting": "Settings applied. Antigravity is restarting~",
        "save_draft_failed": "Failed to save local draft: {exc}",
        "models_empty": "Please enter at least one valid model ID (separate multiple entries with new lines or commas).",
        "models_invalid_format": "Invalid model ID format: {invalid}",
        "models_already_in_list": "All entered models are already in the list~",
        "models_force_added": "Added {count} custom model(s) to the list. Click \"Update & Apply\" to sync to Antigravity~",
        "models_need_key": "Please enter your Micu API Key first to test connectivity (or click the button below to add directly).",
        "models_blocked_403": "Micu vip_3_anti policy blocked external probing (403). If confirmed in Model Square, click \"Add Anyway\" to include them.",
        "models_not_in_catalog": "Model not found in remote available model list",
        "models_unreachable_generic": "Unreachable",
        "part_added": "Verified & added {count} model(s)",
        "part_exists": "{count} already in list",
        "part_unreachable": "{count} unreachable",
        "part_invalid": "{count} invalid",
        "part_sep": ", ",
        "part_end": ".",
        "sync_need_key": "Please enter your Micu API Key before syncing models from the gateway!",
        "sync_unauth_401": "API Key is invalid or expired (401); cannot fetch model catalog.",
        "sync_blocked_403": "Micu vip_3_anti restricts external scripts from listing models (403). Please enter model IDs above and add them directly.",
        "sync_unavailable": "Could not fetch remote model catalog ({err}). Please enter model IDs manually above.",
        "endpoint_unavailable": "endpoint unavailable",
        "sync_added": "Synced and added {count} new model(s) from gateway: {models}",
        "sync_up_to_date": "Found {count} remote model(s); all are already in your list~",
        "proxy_need_key": "Please enter your Micu API Key before switching to proxy mode!",
        "proxy_already_active": "Already in Micu Proxy mode with Antigravity running and unchanged config — no restart needed~",
        "proxy_permission_denied": "Permission denied: cannot write C:\\ProgramData\\Antigravity\\admin_settings.json. Please run as Administrator.",
        "proxy_switch_failed": "Failed to switch to Micu proxy mode: {exc}",
        "official_already_active": "Already in Google Official mode with Antigravity running — no restart needed~",
        "official_permission_denied": "Permission denied: cannot delete admin_settings.json. Please run as Administrator.",
        "official_switch_failed": "Failed to switch back to Google Official mode: {exc}",
    },
}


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

    def _sanitize_custom_models(self, raw_models: Any) -> list[str]:
        if not isinstance(raw_models, (list, tuple)):
            return []
        preset_set = set(PRESET_MODELS)
        seen: set[str] = set()
        result: list[str] = []
        for item in raw_models:
            cleaned = str(item or "").strip()
            if not cleaned or cleaned in preset_set or cleaned in seen:
                continue
            if not MODEL_ID_PATTERN.match(cleaned):
                continue
            seen.add(cleaned)
            result.append(cleaned)
        return result

    def _get_all_models(self, custom_models: list[str] | None = None) -> list[str]:
        custom = self._sanitize_custom_models(
            self._load_local_state().get("custom_models", []) if custom_models is None else custom_models
        )
        return [*PRESET_MODELS, *custom]

    def _build_admin_model_list(self, custom_models: list[str] | None = None) -> list[dict[str, str]]:
        custom = self._sanitize_custom_models(
            self._load_local_state().get("custom_models", []) if custom_models is None else custom_models
        )
        items = [dict(item) for item in MICU_MODEL_LIST]
        existing_ids = {item["modelId"] for item in items}
        for model_id in custom:
            if model_id not in existing_ids:
                items.append({"modelId": model_id})
                existing_ids.add(model_id)
        return items

    def _normalize_model(self, model: str | None, allowed_models: list[str] | None = None) -> str:
        cleaned = str(model or "").strip()
        allowed = PRESET_MODELS if allowed_models is None else allowed_models
        return cleaned if cleaned in allowed else DEFAULT_MODEL

    def _get_admin_mode_info(self) -> tuple[bool, dict[str, Any] | None]:
        admin_data = self._read_json_file(self._admin_config_path)
        gateway = admin_data.get("gateway") if isinstance(admin_data, dict) else None
        is_proxy = isinstance(gateway, dict) and gateway.get("enabled") is True
        return is_proxy, admin_data

    def _normalize_language(self, language: str | None) -> str:
        raw = str(language or "").strip().lower()
        if not raw:
            return ""
        if raw.startswith("en"):
            return "en"
        if raw.startswith("zh"):
            return "zh-CN"
        return DEFAULT_LANGUAGE

    def _active_language(self, state: dict[str, Any] | None = None) -> str:
        st = self._load_local_state() if state is None else state
        lang = st.get("language", "")
        return lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE

    def _msg(self, key: str, lang: str | None = None, **kwargs: Any) -> str:
        resolved_lang = lang if lang in SUPPORTED_LANGUAGES else self._active_language()
        table = BACKEND_MESSAGES.get(resolved_lang, BACKEND_MESSAGES[DEFAULT_LANGUAGE])
        template = table.get(key) or BACKEND_MESSAGES[DEFAULT_LANGUAGE].get(key, key)
        return template.format(**kwargs) if kwargs else template

    def _load_local_state(self) -> dict[str, Any]:
        raw = self._read_json_file(self._local_state_path)
        migrated_from_legacy = False
        if raw is None and self._legacy_local_state_path != self._local_state_path:
            legacy = self._read_json_file(self._legacy_local_state_path)
            if legacy is not None:
                raw = legacy
                migrated_from_legacy = True
        raw = raw or {}
        custom_models = self._sanitize_custom_models(raw.get("custom_models"))
        all_models = [*PRESET_MODELS, *custom_models]
        state: dict[str, Any] = {
            "api_key": str(raw.get("api_key") or "").strip(),
            "default_model": self._normalize_model(raw.get("default_model"), all_models),
            "antigravity_exe_path": str(raw.get("antigravity_exe_path") or "").strip(),
            "custom_models": custom_models,
            "language": self._normalize_language(raw.get("language")),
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
        custom_models: list[str] | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        state = self._load_local_state()
        if custom_models is not None:
            state["custom_models"] = self._sanitize_custom_models(custom_models)
        all_models = [*PRESET_MODELS, *state["custom_models"]]
        if api_key is not None:
            state["api_key"] = api_key.strip()
        if default_model is not None:
            state["default_model"] = self._normalize_model(default_model, all_models)
        else:
            state["default_model"] = self._normalize_model(state["default_model"], all_models)
        if antigravity_exe_path is not None:
            state["antigravity_exe_path"] = antigravity_exe_path.strip()
        if language is not None:
            state["language"] = self._normalize_language(language) or DEFAULT_LANGUAGE
        self._write_json_utf8_no_bom(self._local_state_path, state)
        return state

    def _strip_effort_suffix(self, model_id: str) -> str:
        lower = model_id.lower()
        for suffix in EFFORT_SUFFIXES:
            token = f"-{suffix}"
            if lower.endswith(token) and len(model_id) > len(token):
                return model_id[: -len(token)]
        return model_id

    def _parse_model_inputs(
        self, raw_models: str, expand_efforts: bool = False
    ) -> tuple[list[str], list[str]]:
        tokens = [tok.strip() for tok in re.split(r"[\r\n,，;；\s]+", str(raw_models or "")) if tok.strip()]
        valid: list[str] = []
        invalid: list[str] = []
        seen: set[str] = set()

        for token in tokens:
            cleaned = token[7:] if token.startswith("models/") else token
            if not MODEL_ID_PATTERN.match(cleaned):
                if token not in invalid:
                    invalid.append(token)
                continue

            to_add = [cleaned]
            if expand_efforts and self._strip_effort_suffix(cleaned) == cleaned:
                to_add.extend(f"{cleaned}-{suffix}" for suffix in EFFORT_SUFFIXES)

            for item in to_add:
                if item not in seen:
                    seen.add(item)
                    valid.append(item)

        return valid, invalid

    def _http_get_json(
        self, url: str, headers: dict[str, str], timeout: float = 8.0
    ) -> tuple[int, Any, str]:
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200))
                body = resp.read().decode("utf-8", errors="replace")
                try:
                    return status, json.loads(body), ""
                except Exception:
                    return status, None, self._msg("invalid_json")
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            return int(exc.code), None, err_body or str(exc.reason)
        except Exception as exc:
            return 0, None, str(exc)

    def _extract_model_ids_from_catalog(self, payload: Any) -> list[str]:
        if not isinstance(payload, dict):
            return []
        found: list[str] = []
        seen: set[str] = set()

        # Gemini / GenAI format: {"models": [{"name": "models/gemini-helium"}]}
        if isinstance(payload.get("models"), list):
            for entry in payload["models"]:
                if isinstance(entry, dict):
                    raw_name = str(entry.get("name") or entry.get("id") or "").strip()
                else:
                    raw_name = str(entry or "").strip()
                if raw_name.startswith("models/"):
                    raw_name = raw_name[7:]
                if raw_name and MODEL_ID_PATTERN.match(raw_name) and raw_name not in seen:
                    seen.add(raw_name)
                    found.append(raw_name)

        # OpenAI / New API format: {"data": [{"id": "gemini-helium"}]}
        if isinstance(payload.get("data"), list):
            for entry in payload["data"]:
                if isinstance(entry, dict):
                    raw_id = str(entry.get("id") or entry.get("name") or "").strip()
                else:
                    raw_id = str(entry or "").strip()
                if raw_id.startswith("models/"):
                    raw_id = raw_id[7:]
                if raw_id and MODEL_ID_PATTERN.match(raw_id) and raw_id not in seen:
                    seen.add(raw_id)
                    found.append(raw_id)

        return found

    def _fetch_remote_catalog(self, api_key: str) -> dict[str, Any]:
        """Query read-only model list endpoints on Micu gateway without consuming tokens."""
        base = MICU_GATEWAY_URL.rstrip("/")
        endpoints = (
            (
                f"{base}/v1beta/models",
                {
                    "x-goog-api-key": api_key,
                    "Authorization": f"Bearer {api_key}",
                    "Accept": "application/json",
                },
            ),
            (
                f"{base}/v1/models",
                {
                    "Authorization": f"Bearer {api_key}",
                    "Accept": "application/json",
                },
            ),
        )
        saw_blocked = False
        saw_unauth = False
        last_error = ""

        for url, headers in endpoints:
            status, payload, err = self._http_get_json(url, headers)
            if status == 200:
                models = self._extract_model_ids_from_catalog(payload)
                if models:
                    return {"status": "ok", "models": models, "source": url, "error": ""}
            elif status == 401:
                saw_unauth = True
                last_error = err or "401 Unauthorized"
            elif status == 403:
                saw_blocked = True
                last_error = err or "403 Forbidden"
            else:
                last_error = err or (f"HTTP {status}" if status else self._msg("network_failed"))

        if saw_unauth:
            return {"status": "unauthorized", "models": [], "source": "", "error": last_error}
        if saw_blocked:
            return {"status": "blocked", "models": [], "source": "", "error": last_error}
        return {"status": "unavailable", "models": [], "source": "", "error": last_error}

    def _probe_single_model(self, api_key: str, model_id: str) -> tuple[str, str]:
        """Fallback read-only probe for a single model via GenAI metadata endpoint."""
        base = MICU_GATEWAY_URL.rstrip("/")
        quoted = urllib.parse.quote(model_id, safe="")
        url = f"{base}/v1beta/models/{quoted}"
        status, _, err = self._http_get_json(
            url,
            {
                "x-goog-api-key": api_key,
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
        )
        if status == 200:
            return "reachable", ""
        if status == 401:
            return "unauthorized", err or self._msg("api_key_invalid_401")
        if status == 403:
            return "blocked", err or "403 Forbidden"
        if status in (400, 404):
            return "not_found", err or self._msg("model_not_found", status=status)
        return "error", err or (f"HTTP {status}" if status else self._msg("network_failed"))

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
        """Extract target .exe paths directly from Windows .lnk binary bytes."""
        if not lnk_files:
            return []

        targets: list[str] = []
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
        """Delegate launch to desktop explorer.exe so the client starts without admin elevation."""
        if os.name != "nt" or "," in launch_exe:
            return False

        explorer = shutil.which("explorer.exe") or str(
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "explorer.exe"
        )
        if not Path(explorer).is_file():
            return False

        try:
            subprocess.Popen(
                [explorer, launch_exe],
                cwd=str(Path(launch_exe).parent),
                close_fds=True,
            )
            return True
        except OSError:
            return False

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
                    "message": self._msg("launched_auto"),
                }
            return {
                "client_running": False,
                "restarted": False,
                "launched": False,
                "need_manual_locate": True,
                "exe_path": "",
                "discovered_source": "",
                "message": self._msg("manual_locate_not_running"),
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
                "message": self._msg("manual_locate_after_kill"),
            }

        self._launch_antigravity(launch_exe)
        return {
            "client_running": True,
            "restarted": True,
            "launched": False,
            "need_manual_locate": False,
            "exe_path": launch_exe,
            "discovered_source": "process",
            "message": self._msg("restarting"),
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

    def set_language(self, language: str) -> dict[str, Any]:
        """Persist preferred UI language ('zh-CN' or 'en') to local_state.json."""
        normalized = self._normalize_language(language) or DEFAULT_LANGUAGE
        try:
            saved = self._save_local_state(language=normalized)
        except Exception as exc:
            return {"ok": False, "error": self._msg("save_draft_failed", lang=normalized, exc=exc)}
        return {"ok": True, "language": saved["language"]}

    def save_draft_settings(self, api_key: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
        """Persist API key and model selection to local_state.json without touching IDE or admin config."""
        try:
            state = self._load_local_state()
            all_models = self._get_all_models(state["custom_models"])
            saved = self._save_local_state(
                api_key=str(api_key or "").strip(),
                default_model=self._normalize_model(model, all_models),
            )
        except Exception as exc:
            return {"ok": False, "error": self._msg("save_draft_failed", exc=exc)}
        return {
            "ok": True,
            "api_key": saved["api_key"],
            "default_model": saved["default_model"],
            "custom_models": saved["custom_models"],
            "all_models": self._get_all_models(saved["custom_models"]),
            "language": saved["language"],
        }

    def verify_and_add_models(
        self,
        raw_models: str,
        api_key: str = "",
        expand_efforts: bool = False,
        force_add: bool = False,
    ) -> dict[str, Any]:
        """Batch-parse custom model IDs, probe connectivity, and auto-add reachable ones to the list."""
        candidates, invalid = self._parse_model_inputs(raw_models, expand_efforts=bool(expand_efforts))
        state = self._load_local_state()
        lang = self._active_language(state)
        custom_models = list(state["custom_models"])
        existing_all = set(self._get_all_models(custom_models))

        if not candidates:
            err_msg = self._msg("models_empty", lang=lang)
            if invalid:
                err_msg = self._msg("models_invalid_format", lang=lang, invalid=", ".join(invalid))
            return {
                "ok": False,
                "error": err_msg,
                "invalid": invalid,
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
            }

        already_exists = [m for m in candidates if m in existing_all]
        to_check = [m for m in candidates if m not in existing_all]

        if not to_check:
            return {
                "ok": True,
                "added": [],
                "already_exists": already_exists,
                "unreachable": [],
                "invalid": invalid,
                "blocked_by_policy": False,
                "pending_models": [],
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
                "message": self._msg("models_already_in_list", lang=lang),
            }

        if force_add:
            saved = self._save_local_state(custom_models=[*custom_models, *to_check])
            return {
                "ok": True,
                "added": to_check,
                "already_exists": already_exists,
                "unreachable": [],
                "invalid": invalid,
                "blocked_by_policy": False,
                "pending_models": [],
                "custom_models": saved["custom_models"],
                "all_models": self._get_all_models(saved["custom_models"]),
                "default_model": saved["default_model"],
                "message": self._msg("models_force_added", lang=lang, count=len(to_check)),
            }

        cleaned_key = str(api_key or state["api_key"] or "").strip()
        if not cleaned_key:
            return {
                "ok": False,
                "error": self._msg("models_need_key", lang=lang),
                "invalid": invalid,
                "pending_models": to_check,
                "blocked_by_policy": False,
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
            }

        catalog = self._fetch_remote_catalog(cleaned_key)
        reachable: list[str] = []
        unreachable: list[dict[str, str]] = []

        if catalog["status"] == "unauthorized":
            return {
                "ok": False,
                "error": self._msg("api_key_invalid_401", lang=lang),
                "invalid": invalid,
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
            }

        if catalog["status"] == "blocked":
            return {
                "ok": True,
                "added": [],
                "already_exists": already_exists,
                "unreachable": [],
                "invalid": invalid,
                "blocked_by_policy": True,
                "pending_models": to_check,
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
                "message": self._msg("models_blocked_403", lang=lang),
            }

        if catalog["status"] == "ok":
            remote_set = set(catalog["models"])
            remote_lower = {m.lower() for m in remote_set}
            for model_id in to_check:
                base_id = self._strip_effort_suffix(model_id)
                if (
                    model_id in remote_set
                    or model_id.lower() in remote_lower
                    or base_id in remote_set
                    or base_id.lower() in remote_lower
                ):
                    reachable.append(model_id)
                else:
                    unreachable.append(
                        {"model": model_id, "reason": self._msg("models_not_in_catalog", lang=lang)}
                    )
        else:
            # Fallback: probe each unique base model individually
            probe_cache: dict[str, tuple[str, str]] = {}
            for model_id in to_check:
                probe_target = self._strip_effort_suffix(model_id)
                if probe_target not in probe_cache:
                    probe_cache[probe_target] = self._probe_single_model(cleaned_key, probe_target)
                status_tag, detail = probe_cache[probe_target]
                if status_tag == "unauthorized":
                    return {
                        "ok": False,
                        "error": self._msg("api_key_invalid_401", lang=lang),
                        "invalid": invalid,
                        "custom_models": custom_models,
                        "all_models": self._get_all_models(custom_models),
                        "default_model": state["default_model"],
                    }
                if status_tag == "blocked":
                    return {
                        "ok": True,
                        "added": [],
                        "already_exists": already_exists,
                        "unreachable": [],
                        "invalid": invalid,
                        "blocked_by_policy": True,
                        "pending_models": to_check,
                        "custom_models": custom_models,
                        "all_models": self._get_all_models(custom_models),
                        "default_model": state["default_model"],
                        "message": self._msg("models_blocked_403", lang=lang),
                    }
                if status_tag == "reachable":
                    reachable.append(model_id)
                else:
                    unreachable.append(
                        {
                            "model": model_id,
                            "reason": detail or self._msg("models_unreachable_generic", lang=lang),
                        }
                    )

        saved = state
        if reachable:
            saved = self._save_local_state(custom_models=[*custom_models, *reachable])

        parts: list[str] = []
        if reachable:
            parts.append(self._msg("part_added", lang=lang, count=len(reachable)))
        if already_exists:
            parts.append(self._msg("part_exists", lang=lang, count=len(already_exists)))
        if unreachable:
            parts.append(self._msg("part_unreachable", lang=lang, count=len(unreachable)))
        if invalid:
            parts.append(self._msg("part_invalid", lang=lang, count=len(invalid)))

        sep = self._msg("part_sep", lang=lang)
        end = self._msg("part_end", lang=lang) if parts else ""
        return {
            "ok": True,
            "added": reachable,
            "already_exists": already_exists,
            "unreachable": unreachable,
            "invalid": invalid,
            "blocked_by_policy": False,
            "pending_models": [item["model"] for item in unreachable],
            "custom_models": saved["custom_models"],
            "all_models": self._get_all_models(saved["custom_models"]),
            "default_model": saved["default_model"],
            "message": sep.join(parts) + end,
        }

    def sync_remote_models(self, api_key: str = "") -> dict[str, Any]:
        """Fetch available models from Micu gateway and automatically add any new ones to the list."""
        state = self._load_local_state()
        lang = self._active_language(state)
        custom_models = list(state["custom_models"])
        cleaned_key = str(api_key or state["api_key"] or "").strip()
        if not cleaned_key:
            return {
                "ok": False,
                "error": self._msg("sync_need_key", lang=lang),
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
            }

        catalog = self._fetch_remote_catalog(cleaned_key)
        if catalog["status"] == "unauthorized":
            return {
                "ok": False,
                "error": self._msg("sync_unauth_401", lang=lang),
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
            }
        if catalog["status"] == "blocked":
            return {
                "ok": False,
                "blocked_by_policy": True,
                "error": self._msg("sync_blocked_403", lang=lang),
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
            }
        if catalog["status"] != "ok":
            return {
                "ok": False,
                "error": self._msg(
                    "sync_unavailable",
                    lang=lang,
                    err=catalog["error"] or self._msg("endpoint_unavailable", lang=lang),
                ),
                "custom_models": custom_models,
                "all_models": self._get_all_models(custom_models),
                "default_model": state["default_model"],
            }

        remote_models: list[str] = catalog["models"]
        gemini_models = [m for m in remote_models if "gemini" in m.lower()]
        target_models = gemini_models if gemini_models else remote_models
        existing_all = set(self._get_all_models(custom_models))
        new_models = [m for m in target_models if m not in existing_all]

        saved = state
        if new_models:
            saved = self._save_local_state(custom_models=[*custom_models, *new_models])

        msg = (
            self._msg("sync_added", lang=lang, count=len(new_models), models=", ".join(new_models))
            if new_models
            else self._msg("sync_up_to_date", lang=lang, count=len(target_models))
        )
        return {
            "ok": True,
            "added": new_models,
            "total_remote": len(target_models),
            "custom_models": saved["custom_models"],
            "all_models": self._get_all_models(saved["custom_models"]),
            "default_model": saved["default_model"],
            "message": msg,
        }

    def remove_custom_model(self, model_id: str) -> dict[str, Any]:
        """Remove a custom model from local_state.json and keep default_model valid."""
        target = str(model_id or "").strip()
        state = self._load_local_state()
        remaining = [m for m in state["custom_models"] if m != target]
        saved = self._save_local_state(custom_models=remaining)
        return {
            "ok": True,
            "removed": target,
            "custom_models": saved["custom_models"],
            "all_models": self._get_all_models(saved["custom_models"]),
            "default_model": saved["default_model"],
        }

    def get_status(self) -> dict[str, Any]:
        """Return current mode, saved settings, preset/custom models, and resolved portrait URIs."""
        is_proxy, admin_data = self._get_admin_mode_info()
        gateway = admin_data.get("gateway") if isinstance(admin_data, dict) else None
        models_cfg = admin_data.get("models") if isinstance(admin_data, dict) else None
        mode = "proxy" if is_proxy else "official"

        state = self._load_local_state()
        api_key = state["api_key"]
        default_model = state["default_model"]
        exe_path = state["antigravity_exe_path"]
        custom_models = state["custom_models"]
        all_models = self._get_all_models(custom_models)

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
            default_model = self._normalize_model(models_cfg.get("defaultModelId"), all_models)

        return {
            "ok": True,
            "mode": mode,
            "api_key": api_key,
            "default_model": default_model,
            "antigravity_exe_path": exe_path,
            "admin_config_exists": self._admin_config_path.is_file(),
            "preset_models": PRESET_MODELS,
            "custom_models": custom_models,
            "all_models": all_models,
            "language": state["language"],
            "assets": self._resolve_portrait_data_uris(),
        }

    def switch_to_proxy(self, api_key: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
        """Enable Micu API proxy mode, persist state, and restart or launch Antigravity when needed."""
        state = self._load_local_state()
        lang = self._active_language(state)
        cleaned_key = str(api_key or "").strip()
        if not cleaned_key:
            return {
                "ok": False,
                "error": self._msg("proxy_need_key", lang=lang),
            }

        custom_models = state["custom_models"]
        all_models = self._get_all_models(custom_models)
        cleaned_model = self._normalize_model(model, all_models)

        try:
            self._save_local_state(api_key=cleaned_key, default_model=cleaned_model)

            is_proxy, admin_data = self._get_admin_mode_info()
            gateway = admin_data.get("gateway") if isinstance(admin_data, dict) else {}
            models_cfg = admin_data.get("models") if isinstance(admin_data, dict) else {}
            expected_model_list = self._build_admin_model_list(custom_models)
            config_matches = (
                is_proxy
                and isinstance(gateway, dict)
                and gateway.get("url") == MICU_GATEWAY_URL
                and gateway.get("apiKey") == cleaned_key
                and gateway.get("wireProtocol") == "genai"
                and isinstance(models_cfg, dict)
                and models_cfg.get("defaultModelId") == cleaned_model
                and models_cfg.get("list") == expected_model_list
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
                    "message": self._msg("proxy_already_active", lang=lang),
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
                    "list": expected_model_list,
                },
            }
            self._write_json_utf8_no_bom(self._admin_config_path, config_payload)
            restart_result = self._restart_antigravity_if_running()
            restart_result.setdefault("already_active", False)
        except PermissionError:
            return {
                "ok": False,
                "error": self._msg("proxy_permission_denied", lang=lang),
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": self._msg("proxy_switch_failed", lang=lang, exc=exc),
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
        lang = self._active_language()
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
                    "message": self._msg("official_already_active", lang=lang),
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
                "error": self._msg("official_permission_denied", lang=lang),
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": self._msg("official_switch_failed", lang=lang, exc=exc),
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
