import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))


def install_mock_deps():
    """Install lightweight stubs for pywebview and psutil if not installed locally."""
    if "webview" not in sys.modules:
        webview_mod = types.ModuleType("webview")
        webview_mod.create_window = mock.MagicMock()
        webview_mod.start = mock.MagicMock()
        sys.modules["webview"] = webview_mod

    if "psutil" not in sys.modules:
        psutil_mod = types.ModuleType("psutil")

        class NoSuchProcess(Exception):
            pass

        class AccessDenied(Exception):
            pass

        class ZombieProcess(Exception):
            pass

        class DummyCurrentProcess:
            def __init__(self, pid):
                self.pid = pid

            def parents(self):
                return []

        psutil_mod.NoSuchProcess = NoSuchProcess
        psutil_mod.AccessDenied = AccessDenied
        psutil_mod.ZombieProcess = ZombieProcess
        psutil_mod.Process = DummyCurrentProcess
        psutil_mod.process_iter = mock.MagicMock(return_value=[])
        psutil_mod.wait_procs = mock.MagicMock(return_value=([], []))
        psutil_mod.disk_partitions = mock.MagicMock(return_value=[])
        sys.modules["psutil"] = psutil_mod


install_mock_deps()

import main  # noqa: E402


class FakeProcess:
    def __init__(self, pid: int, name: str, exe: str):
        self.pid = pid
        self.info = {"pid": pid, "name": name, "exe": exe}
        self.killed = False

    def kill(self):
        self.killed = True


class TestSwitcherAPI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.admin_dir = self.root / "ProgramData" / "Antigravity"
        self.admin_cfg = self.admin_dir / "admin_settings.json"
        self.local_state = self.root / "local_state.json"
        self.app_dir = self.root / "app"
        self.res_dir = self.root / "res"
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.res_dir.mkdir(parents=True, exist_ok=True)

        self.api = main.SwitcherAPI(
            admin_config_path=self.admin_cfg,
            local_state_path=self.local_state,
            app_dir=self.app_dir,
            resource_dir=self.res_dir,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _patch_no_discovery(self):
        return mock.patch.multiple(
            self.api,
            _search_registry_for_antigravity=mock.MagicMock(return_value=""),
            _search_path_shims_for_antigravity=mock.MagicMock(return_value=""),
            _search_shortcuts_for_antigravity=mock.MagicMock(return_value=""),
            _search_common_dirs_for_antigravity=mock.MagicMock(return_value=""),
        )

    def test_initial_status_official_with_defaults_and_synced_models(self):
        with mock.patch.object(main.psutil, "process_iter", return_value=[]):
            res = self.api.get_status()
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "official")
        self.assertEqual(res["api_key"], "")
        self.assertEqual(res["default_model"], "gemini-4-neon")
        self.assertEqual(
            res["preset_models"],
            [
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
            ],
        )
        self.assertEqual(res["custom_models"], [])
        self.assertEqual(res["all_models"], res["preset_models"])
        self.assertFalse(res["admin_config_exists"])
        self.assertEqual(res["assets"]["idle"], "")

    def test_removed_models_normalize_to_default(self):
        for obsolete in ("gemini-4-argon", "gemini-3.1-pro"):
            self.local_state.write_text(
                json.dumps({"api_key": "sk-old", "default_model": obsolete}),
                encoding="utf-8",
            )
            with mock.patch.object(main.psutil, "process_iter", return_value=[]):
                res = self.api.get_status()
            self.assertEqual(res["default_model"], "gemini-4-neon")

    def test_save_draft_settings_persists_key_without_touching_admin_config(self):
        res = self.api.save_draft_settings("sk-draft-777", "gemini-4-carbon")
        self.assertTrue(res["ok"])
        self.assertEqual(res["api_key"], "sk-draft-777")
        self.assertEqual(res["default_model"], "gemini-4-carbon")
        self.assertFalse(self.admin_cfg.exists())

        saved = json.loads(self.local_state.read_text(encoding="utf-8"))
        self.assertEqual(saved["api_key"], "sk-draft-777")
        self.assertEqual(saved["default_model"], "gemini-4-carbon")

    def test_switch_to_proxy_rejects_empty_key(self):
        res = self.api.switch_to_proxy("   ", "gemini-4-neon")
        self.assertFalse(res["ok"])
        self.assertIn("API Key", res["error"])
        self.assertFalse(self.admin_cfg.exists())

    def test_switch_to_proxy_when_not_running_and_not_found_prompts_manual_launch(self):
        with mock.patch.object(main.psutil, "process_iter", return_value=[]), self._patch_no_discovery():
            res = self.api.switch_to_proxy("sk-micu-12345", "gemini-4-hydrogen")

        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "proxy")
        self.assertFalse(res["client_running"])
        self.assertFalse(res["restarted"])
        self.assertFalse(res["launched"])
        self.assertTrue(res["need_manual_locate"])

        raw_bytes = self.admin_cfg.read_bytes()
        self.assertFalse(raw_bytes.startswith(b"\xef\xbb\xbf"), "admin_settings.json must NOT have UTF-8 BOM")
        data = json.loads(raw_bytes.decode("utf-8"))
        self.assertEqual(
            data,
            {
                "gateway": {
                    "enabled": True,
                    "url": "https://www.micuapi.ai",
                    "apiKey": "sk-micu-12345",
                    "wireProtocol": "genai",
                },
                "models": {
                    "defaultModelId": "gemini-4-hydrogen",
                    "list": main.MICU_MODEL_LIST,
                },
            },
        )

    def test_switch_when_not_running_auto_discovers_and_launches(self):
        fake_exe = self.root / "Software" / "Antigravity" / "Antigravity.exe"
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_bytes(b"MZ")

        with (
            mock.patch.object(main.psutil, "process_iter", return_value=[]),
            mock.patch.object(self.api, "_search_registry_for_antigravity", return_value=str(fake_exe)),
            mock.patch.object(self.api, "_launch_unelevated_windows", return_value=False),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            res = self.api.switch_to_proxy("sk-auto-launch", "gemini-4-neon")

        self.assertTrue(res["ok"])
        self.assertFalse(res["client_running"])
        self.assertFalse(res["restarted"])
        self.assertTrue(res["launched"])
        self.assertFalse(res["need_manual_locate"])
        self.assertEqual(res["discovered_source"], "registry")
        self.assertEqual(Path(res["exe_path"]), fake_exe.resolve())
        m_popen.assert_called_once()
        self.assertEqual(m_popen.call_args[0][0], [str(fake_exe.resolve())])

    def test_official_already_active_and_running_skips_restart(self):
        fake_exe = self.root / "Antigravity" / "Antigravity.exe"
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_bytes(b"MZ")
        p_main = FakeProcess(77701, "Antigravity.exe", str(fake_exe))

        with (
            mock.patch.object(main.psutil, "process_iter", return_value=[p_main]),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            res = self.api.switch_to_official()

        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "official")
        self.assertTrue(res["already_active"])
        self.assertTrue(res["client_running"])
        self.assertFalse(res["restarted"])
        self.assertFalse(res["launched"])
        self.assertFalse(p_main.killed)
        m_popen.assert_not_called()

    def test_official_already_active_and_closed_auto_launches(self):
        fake_exe = self.root / "Antigravity" / "Antigravity.exe"
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_bytes(b"MZ")
        self.api.save_draft_settings("sk-kept", "gemini-4-neon-xhigh")
        self.api._save_local_state(antigravity_exe_path=str(fake_exe))

        with (
            mock.patch.object(main.psutil, "process_iter", return_value=[]),
            self._patch_no_discovery(),
            mock.patch.object(self.api, "_launch_unelevated_windows", return_value=False),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            res = self.api.switch_to_official()

        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "official")
        self.assertTrue(res["already_active"])
        self.assertFalse(res["client_running"])
        self.assertTrue(res["launched"])
        m_popen.assert_called_once()

    def test_proxy_already_active_same_config_and_running_skips_restart(self):
        fake_exe = self.root / "Antigravity" / "Antigravity.exe"
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_bytes(b"MZ")

        with mock.patch.object(main.psutil, "process_iter", return_value=[]), self._patch_no_discovery():
            self.api.switch_to_proxy("sk-same", "gemini-4-carbon")

        p_main = FakeProcess(77702, "Antigravity.exe", str(fake_exe))
        with (
            mock.patch.object(main.psutil, "process_iter", return_value=[p_main]),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            res = self.api.switch_to_proxy("sk-same", "gemini-4-carbon")

        self.assertTrue(res["ok"])
        self.assertTrue(res["already_active"])
        self.assertTrue(res["client_running"])
        self.assertFalse(res["restarted"])
        self.assertFalse(p_main.killed)
        m_popen.assert_not_called()

    def test_proxy_rewrites_and_restarts_when_existing_config_missing_model_list(self):
        fake_exe = self.root / "Antigravity" / "Antigravity.exe"
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_bytes(b"MZ")

        self.admin_dir.mkdir(parents=True, exist_ok=True)
        self.admin_cfg.write_text(
            json.dumps(
                {
                    "gateway": {
                        "enabled": True,
                        "url": "https://www.micuapi.ai",
                        "apiKey": "sk-legacy",
                        "wireProtocol": "genai",
                    },
                    "models": {
                        "defaultModelId": "gemini-4-neon",
                    },
                }
            ),
            encoding="utf-8",
        )

        p_main = FakeProcess(77703, "Antigravity.exe", str(fake_exe))
        with (
            mock.patch.object(main.psutil, "process_iter", return_value=[p_main]),
            mock.patch.object(main.psutil, "wait_procs", return_value=([], [])),
            mock.patch.object(main.time, "sleep"),
            mock.patch.object(self.api, "_launch_unelevated_windows", return_value=False),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            res = self.api.switch_to_proxy("sk-legacy", "gemini-4-neon")

        self.assertTrue(res["ok"])
        self.assertFalse(res["already_active"])
        self.assertTrue(res["restarted"])
        self.assertTrue(p_main.killed)
        m_popen.assert_called_once()
        data = json.loads(self.admin_cfg.read_text(encoding="utf-8"))
        self.assertEqual(data["models"]["list"], main.MICU_MODEL_LIST)

    def test_manual_launch_capture_then_future_auto_launch_when_closed(self):
        fake_exe = self.root / "CustomDir" / "Antigravity.exe"
        fake_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_exe.write_bytes(b"MZ")

        p_main = FakeProcess(88801, "Antigravity.exe", str(fake_exe))
        with mock.patch.object(main.psutil, "process_iter", return_value=[p_main]):
            cap = self.api.capture_running_client()

        self.assertTrue(cap["ok"])
        self.assertTrue(cap["captured"])
        self.assertEqual(Path(cap["exe_path"]), fake_exe.resolve())
        self.assertFalse(p_main.killed)

        with (
            mock.patch.object(main.psutil, "process_iter", return_value=[]),
            self._patch_no_discovery(),
            mock.patch.object(self.api, "_launch_unelevated_windows", return_value=False),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            res = self.api.switch_to_official()

        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "official")
        self.assertTrue(res["launched"])
        self.assertEqual(res["discovered_source"], "cache")
        m_popen.assert_called_once()
        self.assertEqual(m_popen.call_args[0][0], [str(fake_exe.resolve())])

    def test_switch_to_official_from_proxy_removes_file_and_empty_parent_dir(self):
        with mock.patch.object(main.psutil, "process_iter", return_value=[]), self._patch_no_discovery():
            self.api.switch_to_proxy("sk-micu-999", "gemini-4-neon-xhigh")
            self.assertTrue(self.admin_cfg.is_file())
            self.assertTrue(self.admin_dir.is_dir())

            res = self.api.switch_to_official()

        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "official")
        self.assertFalse(res["already_active"])
        self.assertFalse(self.admin_cfg.exists())
        self.assertFalse(self.admin_dir.exists(), "Empty parent directory should be removed")

        with mock.patch.object(main.psutil, "process_iter", return_value=[]):
            status = self.api.get_status()
        self.assertEqual(status["mode"], "official")
        self.assertEqual(status["api_key"], "sk-micu-999")
        self.assertEqual(status["default_model"], "gemini-4-neon-xhigh")

    def test_process_kill_relaunch_and_self_exclusion(self):
        fake_ide_exe = self.root / "Antigravity" / "Antigravity.exe"
        fake_ide_exe.parent.mkdir(parents=True, exist_ok=True)
        fake_ide_exe.write_bytes(b"MZ")

        fake_helper_exe = self.root / "Antigravity" / "antigravity_helper.exe"
        fake_helper_exe.write_bytes(b"MZ")

        own_pid = main.os.getpid()
        p_self = FakeProcess(own_pid, "AntigravitySwitcher.exe", str(self.root / "AntigravitySwitcher.exe"))
        p_other_switcher = FakeProcess(99901, "AntigravitySwitcher.exe", str(self.root / "AntigravitySwitcher.exe"))
        p_helper = FakeProcess(99902, "antigravity_helper.exe", str(fake_helper_exe))
        p_main = FakeProcess(99903, "Antigravity.exe", str(fake_ide_exe))
        p_unrelated = FakeProcess(99904, "notepad.exe", r"C:\Windows\notepad.exe")

        with (
            mock.patch.object(
                main.psutil,
                "process_iter",
                return_value=[p_self, p_other_switcher, p_helper, p_main, p_unrelated],
            ),
            mock.patch.object(main.psutil, "wait_procs", return_value=([], [])) as m_wait,
            mock.patch.object(main.time, "sleep") as m_sleep,
            mock.patch.object(self.api, "_launch_unelevated_windows", return_value=False),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            res = self.api.switch_to_proxy("sk-live-key", "gemini-4-neon")

        self.assertTrue(res["ok"])
        self.assertTrue(res["client_running"])
        self.assertTrue(res["restarted"])
        self.assertFalse(res["launched"])
        self.assertEqual(Path(res["exe_path"]), fake_ide_exe.resolve())

        self.assertFalse(p_self.killed)
        self.assertFalse(p_other_switcher.killed)
        self.assertFalse(p_unrelated.killed)
        self.assertTrue(p_helper.killed)
        self.assertTrue(p_main.killed)
        m_wait.assert_called_once()
        m_sleep.assert_called_once_with(1)
        m_popen.assert_called_once()
        self.assertEqual(m_popen.call_args[0][0], [str(fake_ide_exe.resolve())])

    def test_extract_and_validate_exe_filters_uninstallers(self):
        good_exe = self.root / "App" / "Antigravity.exe"
        unins_exe = self.root / "App" / "Uninstall Antigravity.exe"
        update_exe = self.root / "App" / "Update.exe"
        good_exe.parent.mkdir(parents=True, exist_ok=True)
        for p in (good_exe, unins_exe, update_exe):
            p.write_bytes(b"MZ")

        self.assertTrue(self.api._is_valid_antigravity_exe(str(good_exe)))
        self.assertFalse(self.api._is_valid_antigravity_exe(str(unins_exe)))
        self.assertFalse(self.api._is_valid_antigravity_exe(str(update_exe)))

        cands = self.api._extract_exe_candidates_from_str(f'"{good_exe}",0')
        self.assertIn(str(good_exe), cands)

    def test_common_dir_bounded_search(self):
        nested = self.root / "CustomSoft" / "AntigravityIDE" / "Antigravity.exe"
        nested.parent.mkdir(parents=True, exist_ok=True)
        nested.write_bytes(b"MZ")

        found = self.api._find_exe_in_dir(self.root / "CustomSoft", max_depth=2)
        self.assertEqual(Path(found), nested.resolve())

    def test_external_portrait_override_priority(self):
        bundled_assets = self.res_dir / "ui" / "assets"
        external_assets = self.app_dir / "ui" / "assets"
        bundled_assets.mkdir(parents=True, exist_ok=True)
        external_assets.mkdir(parents=True, exist_ok=True)

        (bundled_assets / "idle.png").write_bytes(b"BUNDLED_PNG")
        (external_assets / "idle.png").write_bytes(b"EXTERNAL_PNG")
        (bundled_assets / "proxy_mode.png").write_bytes(b"BUNDLED_PROXY")

        with mock.patch.object(main.psutil, "process_iter", return_value=[]):
            status = self.api.get_status()
        self.assertTrue(status["assets"]["idle"].startswith("data:image/png;base64,"))
        self.assertIn("RVhURVJOQUxfUE5H", status["assets"]["idle"])
        self.assertIn("QlVORExFRF9QUk9YWQ==", status["assets"]["proxy_mode"])
        self.assertEqual(status["assets"]["official_mode"], "")

    def test_launch_antigravity_prefers_unelevated_when_admin(self):
        fake_exe = str(self.root / "Antigravity" / "Antigravity.exe")
        with (
            mock.patch.object(main.os, "name", "nt"),
            mock.patch.object(main, "is_admin", return_value=True),
            mock.patch.object(self.api, "_launch_unelevated_windows", return_value=True) as m_unelev,
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            self.api._launch_antigravity(fake_exe)

        m_unelev.assert_called_once_with(fake_exe)
        m_popen.assert_not_called()

    def test_launch_antigravity_falls_back_to_popen_when_unelevated_fails(self):
        fake_exe = str(self.root / "Antigravity" / "Antigravity.exe")
        with (
            mock.patch.object(main.os, "name", "nt"),
            mock.patch.object(main, "is_admin", return_value=True),
            mock.patch.object(self.api, "_launch_unelevated_windows", return_value=False) as m_unelev,
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            self.api._launch_antigravity(fake_exe)

        m_unelev.assert_called_once_with(fake_exe)
        m_popen.assert_called_once()
        self.assertEqual(m_popen.call_args[0][0], [fake_exe])

    def test_launch_antigravity_uses_popen_directly_when_not_admin(self):
        fake_exe = str(self.root / "Antigravity" / "Antigravity.exe")
        with (
            mock.patch.object(main.os, "name", "nt"),
            mock.patch.object(main, "is_admin", return_value=False),
            mock.patch.object(self.api, "_launch_unelevated_windows") as m_unelev,
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            self.api._launch_antigravity(fake_exe)

        m_unelev.assert_not_called()
        m_popen.assert_called_once()
        self.assertEqual(m_popen.call_args[0][0], [fake_exe])

    def test_default_state_path_uses_appdata_on_windows(self):
        fake_appdata = str(self.root / "Roaming")
        with (
            mock.patch.object(main.os, "name", "nt"),
            mock.patch.dict(main.os.environ, {"APPDATA": fake_appdata}, clear=False),
        ):
            resolved = main.get_default_state_path()

        self.assertEqual(
            resolved,
            (Path(fake_appdata) / "AntigravitySwitcher" / "local_state.json").resolve(),
        )

    def test_legacy_local_state_migrates_to_appdata_state_path(self):
        legacy_file = self.app_dir / "local_state.json"
        legacy_file.write_text(
            json.dumps(
                {
                    "api_key": "sk-legacy-123",
                    "default_model": "gemini-4-carbon",
                    "antigravity_exe_path": "",
                }
            ),
            encoding="utf-8",
        )
        self.assertFalse(self.local_state.exists())

        with mock.patch.object(main.psutil, "process_iter", return_value=[]):
            status = self.api.get_status()

        self.assertEqual(status["api_key"], "sk-legacy-123")
        self.assertEqual(status["default_model"], "gemini-4-carbon")
        self.assertTrue(self.local_state.is_file())
        migrated = json.loads(self.local_state.read_text(encoding="utf-8"))
        self.assertEqual(migrated["api_key"], "sk-legacy-123")
        self.assertEqual(migrated["default_model"], "gemini-4-carbon")

    def test_launch_unelevated_windows_delegates_to_explorer(self):
        fake_explorer = self.root / "explorer.exe"
        fake_explorer.write_bytes(b"MZ")
        fake_exe = str(self.root / "Antigravity" / "Antigravity.exe")

        with (
            mock.patch.object(main.os, "name", "nt"),
            mock.patch.object(main.shutil, "which", return_value=str(fake_explorer)),
            mock.patch.object(main.subprocess, "Popen") as m_popen,
        ):
            ok = self.api._launch_unelevated_windows(fake_exe)

        self.assertTrue(ok)
        m_popen.assert_called_once()
        self.assertEqual(m_popen.call_args[0][0], [str(fake_explorer), fake_exe])

    def test_launch_unelevated_windows_skips_comma_path(self):
        with mock.patch.object(main.os, "name", "nt"):
            self.assertFalse(self.api._launch_unelevated_windows(r"C:\Apps,Inc\Antigravity.exe"))

    def test_verify_and_add_models_batch_catalog_auto_adds_reachable_only(self):
        remote_catalog = {
            "status": "ok",
            "models": ["gemini-4-neon", "gemini-helium", "gemini-4-lithium"],
            "source": "https://www.micuapi.ai/v1beta/models",
            "error": "",
        }
        with mock.patch.object(self.api, "_fetch_remote_catalog", return_value=remote_catalog):
            res = self.api.verify_and_add_models(
                "gemini-4-lithium, gemini-helium-high\ngemini-fake-999; gemini-helium",
                api_key="sk-test-key",
            )

        self.assertTrue(res["ok"])
        self.assertFalse(res["blocked_by_policy"])
        self.assertEqual(res["added"], ["gemini-4-lithium", "gemini-helium-high"])
        self.assertEqual(res["already_exists"], ["gemini-helium"])
        self.assertEqual(len(res["unreachable"]), 1)
        self.assertEqual(res["unreachable"][0]["model"], "gemini-fake-999")
        self.assertEqual(res["custom_models"], ["gemini-4-lithium", "gemini-helium-high"])

        # Custom models persist and are written into admin_settings.json models.list
        with mock.patch.object(main.psutil, "process_iter", return_value=[]), self._patch_no_discovery():
            sw = self.api.switch_to_proxy("sk-test-key", "gemini-4-lithium")
        self.assertTrue(sw["ok"])
        self.assertEqual(sw["default_model"], "gemini-4-lithium")
        admin_data = json.loads(self.admin_cfg.read_text(encoding="utf-8"))
        self.assertEqual(admin_data["models"]["defaultModelId"], "gemini-4-lithium")
        self.assertIn({"modelId": "gemini-4-lithium"}, admin_data["models"]["list"])
        self.assertIn({"modelId": "gemini-helium-high"}, admin_data["models"]["list"])

    def test_verify_and_add_models_handles_403_policy_and_force_add_with_efforts(self):
        blocked_catalog = {
            "status": "blocked",
            "models": [],
            "source": "",
            "error": "403 Forbidden",
        }
        with mock.patch.object(self.api, "_fetch_remote_catalog", return_value=blocked_catalog):
            res = self.api.verify_and_add_models(
                "gemini-4-beryllium",
                api_key="sk-vip",
                expand_efforts=True,
                force_add=False,
            )

        self.assertTrue(res["ok"])
        self.assertTrue(res["blocked_by_policy"])
        self.assertEqual(res["added"], [])
        self.assertEqual(
            res["pending_models"],
            [
                "gemini-4-beryllium",
                "gemini-4-beryllium-low",
                "gemini-4-beryllium-medium",
                "gemini-4-beryllium-high",
                "gemini-4-beryllium-xhigh",
            ],
        )

        forced = self.api.verify_and_add_models(
            "\n".join(res["pending_models"]),
            api_key="sk-vip",
            force_add=True,
        )
        self.assertTrue(forced["ok"])
        self.assertEqual(forced["added"], res["pending_models"])
        self.assertEqual(forced["custom_models"], res["pending_models"])

    def test_sync_remote_models_and_remove_custom_model(self):
        remote_catalog = {
            "status": "ok",
            "models": ["gemini-4-neon", "gemini-helium", "gemini-5-alpha", "claude-sonnet-5"],
            "source": "https://www.micuapi.ai/v1/models",
            "error": "",
        }
        with mock.patch.object(self.api, "_fetch_remote_catalog", return_value=remote_catalog):
            sync_res = self.api.sync_remote_models("sk-sync")

        self.assertTrue(sync_res["ok"])
        self.assertEqual(sync_res["added"], ["gemini-5-alpha"])
        self.assertEqual(sync_res["custom_models"], ["gemini-5-alpha"])

        self.api.save_draft_settings("sk-sync", "gemini-5-alpha")
        rm_res = self.api.remove_custom_model("gemini-5-alpha")
        self.assertTrue(rm_res["ok"])
        self.assertEqual(rm_res["custom_models"], [])
        self.assertEqual(rm_res["default_model"], "gemini-4-neon")

    def test_set_language_persists_and_localizes_backend_messages(self):
        res_en = self.api.set_language("en-US")
        self.assertTrue(res_en["ok"])
        self.assertEqual(res_en["language"], "en")

        with mock.patch.object(main.psutil, "process_iter", return_value=[]):
            status = self.api.get_status()
        self.assertEqual(status["language"], "en")

        err_en = self.api.switch_to_proxy("   ", "gemini-4-neon")
        self.assertFalse(err_en["ok"])
        self.assertIn("Please enter your Micu API Key", err_en["error"])

        res_zh = self.api.set_language("zh-CN")
        self.assertTrue(res_zh["ok"])
        self.assertEqual(res_zh["language"], "zh-CN")

        err_zh = self.api.switch_to_proxy("   ", "gemini-4-neon")
        self.assertFalse(err_zh["ok"])
        self.assertIn("请先填写米醋 API Key", err_zh["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
