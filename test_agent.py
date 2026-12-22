import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if sys.platform == "win32":
    import agent
from playback import Playback, SHIFT_PERIOD_MS, image_rect
from storage import clean_config, read_bitmap, read_json, save_bitmap, write_json


@unittest.skipUnless(sys.platform == "win32", "Win32 band verification")
class WindowBandTests(unittest.TestCase):
    def test_wrong_band_discarded_before_show(self):
        with patch.object(agent.user32, "CreateWindowExW", return_value=91), \
                patch.object(agent, "_get_band"), patch.object(agent, "window_band", return_value=1), \
                patch.object(agent, "current_token_ui_access", return_value=False), \
                patch.object(agent.user32, "DestroyWindow") as destroy:
            with self.assertRaisesRegex(agent.BandUnavailable, "ui_access=False"):
                agent.OverlayWindow((0, 0, 1, 1))
            destroy.assert_called_once_with(91)

    def test_missing_interface_does_not_create_desktop_window(self):
        with patch.object(agent, "_get_band", None), patch.object(agent.user32, "CreateWindowExW") as create:
            with self.assertRaises(agent.BandUnavailable):
                agent.OverlayWindow((0, 0, 1, 1))
            create.assert_not_called()

    def test_requested_band_and_click_through_styles(self):
        with patch.object(agent.user32, "CreateWindowExW", return_value=91) as create, \
                patch.object(agent, "_get_band"), patch.object(agent, "window_band", return_value=2):
            window = agent.OverlayWindow((0, 0, 1, 1))
            self.assertEqual(window.hwnd, 91)
            self.assertEqual(create.call_args.args[0], 0x0A0800A8)
            self.assertEqual(create.call_args.args[3], agent.WS_POPUP)
            mask = agent.WS_EX_LAYERED | agent.WS_EX_TRANSPARENT | agent.WS_EX_NOACTIVATE
            self.assertEqual(create.call_args.args[0] & mask, mask)

    def test_prepare_sets_capture_exclusion_peek_exclusion_and_alpha_only(self):
        with patch.object(agent.user32, "CreateWindowExW", return_value=91), \
                patch.object(agent, "_get_band"), patch.object(agent, "window_band", return_value=2), \
                patch.object(agent.user32, "SetWindowDisplayAffinity", return_value=1) as affinity, \
                patch.object(agent.dwmapi, "DwmSetWindowAttribute", return_value=0) as dwm, \
                patch.object(agent.user32, "SetLayeredWindowAttributes", return_value=1) as layered:
            window = agent.OverlayWindow((0, 0, 1, 1))
            with patch.object(window, "draw") as draw:
                window.prepare((1, 1, b"\x00\x00\x00\xff"), "stretch")
            affinity.assert_called_once_with(91, agent.WDA_EXCLUDEFROMCAPTURE)
            self.assertEqual(dwm.call_args.args[0], 91)
            self.assertEqual(dwm.call_args.args[1], agent.DWMWA_EXCLUDED_FROM_PEEK)
            layered.assert_called_once_with(91, 0, 255, agent.LWA_ALPHA)
            draw.assert_called_once()

    def test_band_probe_destroys_its_window(self):
        with patch.object(agent, "create_overlay_popup", return_value=55), \
                patch.object(agent, "_get_band"), \
                patch.object(agent, "window_band", return_value=2), \
                patch.object(agent.user32, "DestroyWindow") as destroy:
            self.assertEqual(agent.probe_overlay_band(), 2)
            destroy.assert_called_once_with(55)


@unittest.skipUnless(sys.platform == "win32", "Win32 token verification")
class TokenUIAccessTests(unittest.TestCase):
    def test_process_entry_struct_size_matches_platform(self):
        import ctypes
        expected = 568 if ctypes.sizeof(ctypes.c_void_p) == 8 else 556
        self.assertEqual(ctypes.sizeof(agent.PROCESSENTRY32W), expected)

    def test_duplicate_token_sets_session_and_ui_access(self):
        calls = []

        def fake_dup(_src, _access, _attr, _level, _kind, out):
            out._obj.value = 123
            return 1

        def fake_set(handle, info_class, ptr, size):
            calls.append((handle.value, info_class, ptr._obj.value, size))
            return 1

        with patch.object(agent.advapi32, "DuplicateTokenEx", side_effect=fake_dup), \
                patch.object(agent.advapi32, "SetTokenInformation", side_effect=fake_set), \
                patch.object(agent, "token_ui_access", return_value=True):
            dup, ui_access = agent.duplicate_primary_token_for_session(10, 1, "self", agent.MAXIMUM_ALLOWED)
        self.assertEqual(dup.value, 123)
        self.assertTrue(ui_access)
        self.assertEqual(calls, [(123, agent.TOKEN_SESSION_ID, 1, 4), (123, agent.TOKEN_UIACCESS, 1, 4)])

    def test_duplicate_token_reports_false_when_ui_access_denied(self):
        def fake_dup(_src, _access, _attr, _level, _kind, out):
            out._obj.value = 123
            return 1

        def fake_set(_handle, info_class, _ptr, _size):
            return 1 if info_class == agent.TOKEN_SESSION_ID else 0

        with patch.object(agent.advapi32, "DuplicateTokenEx", side_effect=fake_dup), \
                patch.object(agent.advapi32, "SetTokenInformation", side_effect=fake_set), \
                patch.object(agent, "token_ui_access", return_value=False):
            dup, ui_access = agent.duplicate_primary_token_for_session(10, 1, "self", agent.MAXIMUM_ALLOWED)
        self.assertEqual(dup.value, 123)
        self.assertFalse(ui_access)

    def test_prepare_agent_token_prefers_self_when_ui_access_granted(self):
        def fake_open(_proc, _access, out):
            out._obj.value = 10
            return 1

        with patch.object(agent.advapi32, "OpenProcessToken", side_effect=fake_open), \
                patch.object(agent, "duplicate_primary_token_for_session", return_value=(99, True)) as dup, \
                patch.object(agent, "find_winlogon_pid") as find_wl, \
                patch.object(agent.kernel32, "CloseHandle"):
            handle, source, ui_access = agent.prepare_agent_token(1)
        self.assertEqual((handle, source, ui_access), (99, "self", True))
        dup.assert_called_once()
        find_wl.assert_not_called()

    def test_prepare_agent_token_falls_back_to_winlogon_and_closes_self_dup(self):
        def fake_open(_handle, _access, out):
            out._obj.value = 10
            return 1

        with patch.object(agent.advapi32, "OpenProcessToken", side_effect=fake_open), \
                patch.object(agent, "find_winlogon_pid", return_value=777), \
                patch.object(agent.kernel32, "OpenProcess", return_value=20), \
                patch.object(agent, "duplicate_primary_token_for_session",
                             side_effect=[(91, False), (92, True)]) as dup, \
                patch.object(agent.kernel32, "CloseHandle") as close:
            handle, source, ui_access = agent.prepare_agent_token(1)
        self.assertEqual((handle, source, ui_access), (92, "winlogon", True))
        self.assertEqual(dup.call_args_list[1].args[2:], ("winlogon", agent.TOKEN_ALL_ACCESS))
        close.assert_any_call(91)

    def test_prepare_agent_token_keeps_self_dup_if_winlogon_fails(self):
        def fake_open(_handle, _access, out):
            out._obj.value = 10
            return 1

        with patch.object(agent.advapi32, "OpenProcessToken", side_effect=fake_open), \
                patch.object(agent, "find_winlogon_pid", return_value=None), \
                patch.object(agent.kernel32, "CloseHandle"):
            with patch.object(agent, "duplicate_primary_token_for_session", return_value=(91, False)):
                handle, source, ui_access = agent.prepare_agent_token(1)
        self.assertEqual((handle, source, ui_access), (91, "self", False))


@unittest.skipUnless(sys.platform == "win32", "Win32 trust verification")
class TrustedExecutableTests(unittest.TestCase):
    def test_extract_exe_path_variants(self):
        self.assertEqual(
            agent._extract_exe_path('"D:\\Apps\\UU\\GameViewerService.exe" --service GameViewerService'),
            Path(r"D:\Apps\UU\GameViewerService.exe"),
        )
        self.assertEqual(
            agent._extract_exe_path(r"D:\UU\GameViewer.exe,0"),
            Path(r"D:\UU\GameViewer.exe"),
        )
        self.assertIsNone(agent._extract_exe_path(""))

    def test_custom_directory_accepted_via_hklm_root(self):
        custom_exe = Path(r"D:\Custom\GameViewer\bin\GameViewerServer.exe")
        with patch.object(agent, "_registry_uu_roots", return_value=[Path(r"D:\Custom\GameViewer")]), \
                patch.object(agent, "verify_netease_signature", return_value=False):
            self.assertTrue(agent.trusted_uu_executable(str(custom_exe)))

    def test_custom_directory_accepted_via_netease_signature(self):
        custom_exe = Path(r"E:\Portable\GameViewer\bin\GameViewerServer.exe")
        with patch.object(agent, "_registry_uu_roots", return_value=[]), \
                patch.object(agent, "verify_netease_signature", return_value=True):
            self.assertTrue(agent.trusted_uu_executable(str(custom_exe)))

    def test_untrusted_location_and_unsigned_rejected(self):
        fake = Path(r"C:\Temp\GameViewerServer.exe")
        with patch.object(agent, "_registry_uu_roots", return_value=[]), \
                patch.object(agent, "verify_netease_signature", return_value=False):
            self.assertFalse(agent.trusted_uu_executable(str(fake)))

    def test_wrong_executable_name_rejected_even_in_registered_dir(self):
        with patch.object(agent, "_registry_uu_roots", return_value=[Path(r"D:\Custom\GameViewer")]):
            self.assertFalse(agent.trusted_uu_executable(r"D:\Custom\GameViewer\bin\other.exe"))

    def test_netease_signer_matching(self):
        self.assertTrue(agent._is_netease_signer("NetEase (Hangzhou) Network Co., Ltd"))
        self.assertTrue(agent._is_netease_signer("NetEase (Hangzhou) Network Co., Ltd."))
        self.assertFalse(agent._is_netease_signer("Microsoft Corporation"))
        self.assertFalse(agent._is_netease_signer("FakeNetEase Studio"))


class MonitorMenuTests(unittest.TestCase):
    def test_single_monitor_hides_individual_entry(self):
        import app
        entries = app.monitor_menu_entries([("2560 × 1440", r"\\.\DISPLAY1", True)])
        self.assertEqual(entries, [("默认 · 全部屏幕", "")])

    def test_multi_monitor_lists_primary_and_secondary(self):
        import app
        entries = app.monitor_menu_entries([
            ("2560 × 1440", r"\\.\DISPLAY1", True),
            ("1920 × 1080", r"\\.\DISPLAY2", False),
            ("1920 × 1200", r"\\.\DISPLAY3", False),
        ])
        self.assertEqual(entries, [
            ("默认 · 全部屏幕", ""),
            ("主屏  (2560 × 1440)", r"\\.\DISPLAY1"),
            ("副屏 2  (1920 × 1080)", r"\\.\DISPLAY2"),
            ("副屏 3  (1920 × 1200)", r"\\.\DISPLAY3"),
        ])


@unittest.skipUnless(sys.platform == "win32", "The native guard runs on Windows")
class GuardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.guard = agent.Agent(self.root, self.root / "runtime", 1, test_mode=True)
        self.patch(agent, "window_band", return_value=2)
        self.target = agent.PrivacyWindow(42, 100, 101, 123, "GameViewerServer.exe")
        self.position = (0, 0)
        self.monitors = [agent.Monitor("display1", (0, 0, 100, 100)),
                         agent.Monitor("display2", (100, 0, 200, 100))]
        self.asset = save_bitmap(self.root, 1, 1, b"\x00\x00\x00\xff")
        self.config = self.root / "config.json"
        write_json(self.config, {"asset": self.asset})
        self.patch(agent, "find_privacy_windows", return_value=([self.target], False))
        self.patch(agent, "get_monitors", return_value=self.monitors)
        self.patch(agent, "window_identity", return_value=self.target)
        self.patch(agent, "window_rect", side_effect=lambda _hwnd: (*self.position, 100, 100))
        self.patch(agent.user32, "IsWindowVisible", return_value=True)
        self.patch(agent.user32, "IsWindow", return_value=True)
        self.move = self.patch(agent, "move_window", side_effect=self.move_window)
        self.overlay = self.patch(agent, "OverlayWindow")

    def patch(self, obj, name, **kwargs):
        mock = patch.object(obj, name, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def move_window(self, _hwnd, x, y):
        self.position = (x, y)

    def test_second_monitor_failure_keeps_original_window(self):
        self.overlay.return_value.prepare.side_effect = [None, RuntimeError("屏幕绘制失败")]
        with self.assertRaisesRegex(RuntimeError, "屏幕绘制失败") as error:
            self.guard.tick()
        self.guard.fail(str(error.exception))
        self.move.assert_not_called()
        self.assertFalse(self.guard.journal_path.exists())
        self.assertEqual(read_json(self.guard.status_path)["state"], "error")

    def test_pause_restores_original_before_destroying_overlays(self):
        self.guard.tick()
        self.assertNotEqual(self.position, (0, 0))
        self.overlay.return_value.destroy.side_effect = lambda: self.assertEqual(self.position, (0, 0))
        write_json(self.config, {"asset": self.asset, "enabled": False})
        self.guard.tick()
        self.assertEqual(read_json(self.guard.status_path)["state"], "paused")
        self.assertFalse(self.guard.journal_path.exists())

    def test_status_write_failure_keeps_the_overlay(self):
        self.guard.tick()
        parked = self.position
        self.assertNotEqual(parked, (0, 0))
        # 状态文件被短暂占用时，写失败只应重试，不能升级成替换失败并撤下覆盖层
        self.patch(agent, "write_json", side_effect=PermissionError("文件被占用"))
        self.guard.tick()
        self.assertEqual(self.position, parked)
        self.overlay.return_value.destroy.assert_not_called()
        self.assertEqual(read_json(self.guard.status_path)["state"], "active")

    def test_new_agent_recovers_parked_window(self):
        self.guard.tick()
        restarted = agent.Agent(self.root, self.root / "runtime", 1, test_mode=True)
        self.assertTrue(restarted.recover())
        self.assertEqual(self.position, (0, 0))
        self.assertFalse(restarted.journal_path.exists())

    def test_corrupt_asset_is_rejected(self):
        path = self.root / "bitmaps" / f"{self.asset}.bin"
        path.write_bytes(path.read_bytes()[:-1] + b"\x01")
        with self.assertRaisesRegex(ValueError, "校验失败"):
            read_bitmap(self.root, self.asset)
        self.move.assert_not_called()

    def test_coverage_can_be_limited_to_selected_monitors(self):
        write_json(self.config, {"asset": self.asset, "monitors": {"display2": {"covered": False}}})
        self.guard.tick()
        self.overlay.assert_called_once_with(self.monitors[0].rect)
        self.assertEqual(read_json(self.guard.status_path)["detail"], "Band 2 已验证 · 已覆盖 1 / 2 块屏幕")

    def test_band_denied_keeps_native_without_repeated_attempts(self):
        self.overlay.side_effect = agent.BandUnavailable("错误 5")
        self.guard.tick()
        self.guard.tick()
        self.move.assert_not_called()
        self.overlay.assert_called_once()
        self.assertFalse(self.guard.journal_path.exists())
        self.assertEqual(read_json(self.guard.status_path)["state"], "native")

    def test_second_monitor_band_failure_cleans_first(self):
        first = self.overlay.return_value
        self.overlay.side_effect = [first, agent.BandUnavailable("Band 2")]
        self.guard.tick()
        first.destroy.assert_called_once()
        self.move.assert_not_called()
        self.assertFalse(self.guard.overlays)

    def test_lost_cover_restores_native(self):
        self.guard.tick()
        self.overlay.return_value.keep_top.return_value = False
        self.guard.tick()
        self.assertEqual(self.position, (0, 0))
        self.assertFalse(self.guard.journal_path.exists())

    def test_excluding_all_monitors_leaves_original_alone(self):
        write_json(self.config, {"asset": self.asset,
                                 "monitors": {monitor.name: {"covered": False} for monitor in self.monitors}})
        self.guard.tick()
        self.move.assert_not_called()
        self.overlay.assert_not_called()
        self.assertEqual(read_json(self.guard.status_path)["state"], "paused")

    def test_bad_future_frame_prevents_moving_original(self):
        write_json(self.config, {"source": "gif", "frames": [[self.asset, 70], ["f" * 64, 100]]})
        with self.assertRaises(FileNotFoundError):
            self.guard.tick()
        self.move.assert_not_called()

    def test_animation_failure_after_activation_restores_original(self):
        later = save_bitmap(self.root, 1, 1, b"\x22\x00\x00\xff")
        write_json(self.config, {"source": "gif", "frames": [[self.asset, 70], [later, 100]]})
        self.guard.tick()
        (self.root / "bitmaps" / f"{later}.bin").unlink()
        with self.assertRaises(FileNotFoundError) as error:
            self.guard.animate(self.guard.play_started_ms + 70)
        self.guard.fail(str(error.exception))
        self.assertEqual(self.position, (0, 0))
        self.assertEqual(read_json(self.guard.status_path)["state"], "error")


class PlaybackTests(unittest.TestCase):
    def test_gif_delays_and_slideshow_interval(self):
        assets = "a" * 64, "b" * 64
        entry = clean_config({"source": "gif", "frames": [[assets[0], 70], [assets[1], 130]]})
        gif = Playback.from_settings(entry)
        self.assertEqual(gif.sample(69), (assets[0], (0, 0), 1))
        self.assertEqual(gif.sample(70), (assets[1], (0, 0), 130))
        self.assertEqual(gif.sample(200), (assets[0], (0, 0), 70))
        slides = Playback.from_settings({**entry, "source": "slideshow", "interval": 3})
        self.assertEqual(slides.sample(2999)[0], assets[0])
        self.assertEqual(slides.sample(3000)[0], assets[1])

    def test_oled_shift_keeps_fill_modes_covering_the_screen(self):
        playback = Playback.from_settings(clean_config({"asset": "a" * 64, "shift": True}))
        offset = playback.sample(SHIFT_PERIOD_MS)[1]
        self.assertEqual(offset, (2, 0))
        for fit in ("cover", "stretch"):
            x, y, width, height = image_rect(1920, 1080, 1080, 1920, fit, True, offset)
            self.assertLessEqual(x, 0)
            self.assertLessEqual(y, 0)
            self.assertGreaterEqual(x + width, 1080)
            self.assertGreaterEqual(y + height, 1920)


if __name__ == "__main__":
    unittest.main()
