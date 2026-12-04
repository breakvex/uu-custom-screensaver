import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if sys.platform == "win32":
    import agent
from playback import Playback, SHIFT_PERIOD_MS, image_rect
from storage import clean_config, read_bitmap, read_json, save_bitmap, write_json


@unittest.skipUnless(sys.platform == "win32", "The native guard runs on Windows")
class GuardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.guard = agent.Agent(self.root, self.root / "runtime", 1, test_mode=True)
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
        self.assertEqual(read_json(self.guard.status_path)["detail"], "已覆盖 1 / 2 块屏幕")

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
