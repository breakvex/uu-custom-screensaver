"""Verify the local REA evidence and compare Win32 styles on off-screen popups."""
from pathlib import Path
import ctypes
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent


def check_metadata():
    folder = ROOT / "build" / "rea-uu"
    for path in sorted(folder.glob("GameViewer*.json")):
        evidence = json.loads(path.read_text(encoding="utf-8-sig"))
        filename = Path(evidence["subject"]["name"])
        data = filename.read_bytes()
        if hashlib.sha256(data).hexdigest() != evidence["subject"]["digest"]["sha256"]:
            raise ValueError(f"REA evidence is stale for {filename.name}")
        resources = evidence["normalized_result"]["resources"]
        for res in resources:
            if res["type"].get("id") != 24:
                continue
            payload = res["payload"]
            loc = payload["location"]
            manifest = data[loc["offset"]:loc["offset"] + loc["bytes"]]
            if hashlib.sha256(manifest).hexdigest() != payload["sha256"]:
                raise ValueError("Resource hash mismatch")
            print(filename.name, "manifest:", "uiAccess" if b"uiAccess=" in manifest else "no uiAccess declaration")


def check_style(name, style):
    u = agent.user32
    hwnd = u.CreateWindowExW(style, "UUPrivacyOverlayWindow", "", agent.WS_POPUP,
                            -5000, -5000, 4, 4, None, None, agent.kernel32.GetModuleHandleW(None), None)
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        before = agent.window_band(hwnd)
        if not u.SetWindowDisplayAffinity(hwnd, agent.WDA_EXCLUDEFROMCAPTURE):
            raise ctypes.WinError(ctypes.get_last_error())
        if not u.SetLayeredWindowAttributes(hwnd, 0x00FF00, 255, 3):
            raise ctypes.WinError(ctypes.get_last_error())
        u.ShowWindow(hwnd, agent.SW_SHOWNOACTIVATE)
        agent.pump_messages()
        print(name, hex(style), "before", before, "shown", agent.window_band(hwnd))
    finally:
        u.DestroyWindow(hwnd)


if __name__ == "__main__":
    check_metadata()
    agent.register_overlay_class()
    check_style("legacy", 0x080800A8)
    check_style("UU observed", agent.OVERLAY_EX_STYLE)

