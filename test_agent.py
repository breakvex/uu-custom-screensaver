import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import agent
from storage import read_bitmap, read_json, save_bitmap, write_json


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


if __name__ == "__main__":
    unittest.main()
