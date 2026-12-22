import sys
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    import taskbar_guard as t


@unittest.skipUnless(sys.platform == "win32", "Win32 taskbar")
class TaskbarTests(unittest.TestCase):
    def setUp(self):
        self.guard = t.TaskbarGuard()
        self.monitors = ((0, 0, 2560, 1440),)

    def test_taskbar_then_xaml_preview_then_desktop(self):
        with patch.object(t, "pointer_target") as target, patch.object(t.time, "monotonic") as clock:
            clock.return_value = 10
            target.return_value = (1656, 1416, "Shell_TrayWnd", 42)
            self.assertTrue(self.guard.wants_native(self.monitors))
            clock.return_value = 10.3
            target.return_value = (1656, 1260, "XamlExplorerHostIslandWindow_WASDK", 42)
            self.assertTrue(self.guard.wants_native(self.monitors))
            target.return_value = (1656, 980, "Progman", 42)
            clock.return_value = 11
            self.assertTrue(self.guard.wants_native(self.monitors))
            clock.return_value = 11.3
            self.assertFalse(self.guard.wants_native(self.monitors))

    def test_secondary_taskbar_on_selected_display_only(self):
        with patch.object(t, "pointer_target", return_value=(-1800, 1040, "Shell_SecondaryTrayWnd", 42)):
            self.assertFalse(self.guard.wants_native(self.monitors))
            self.assertTrue(self.guard.wants_native(((-1920, 0, 0, 1080),)))

    def test_missing_pointer_keeps_native(self):
        with patch.object(t, "pointer_target", return_value=None):
            self.assertTrue(self.guard.wants_native(self.monitors))

    def test_no_window_creation_or_input_api(self):
        with patch.object(t, "u") as u:
            self.guard.wants_native(self.monitors)
            self.assertEqual([call[0] for call in u.method_calls],
                             ["GetCursorPos", "WindowFromPoint", "GetAncestor",
                              "GetClassNameW", "GetWindowThreadProcessId"])
