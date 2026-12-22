"""Off-screen GDI integration check. Does not simulate a successful band readback."""
import ctypes
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent as a

def main():
    a.register_overlay_class()
    a.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    monitors = a.get_monitors()
    x = min(m.rect[0] for m in monitors) - 100
    y = min(m.rect[1] for m in monitors) - 100
    rect = (x, y, x + 32, y + 32)
    a.gdi32.GetPixel.argtypes = [a.wt.HDC, ctypes.c_int, ctypes.c_int]
    a.gdi32.GetPixel.restype = a.wt.DWORD
    # Exercise the renderer in the process's REAL current band, without moving UU.
    probe = a.create_overlay_popup(rect)
    band = a.window_band(probe)
    a.user32.DestroyWindow(probe)
    assert band is not None
    with patch.object(a, 'ZBID_UIACCESS', band):
        a.user32.GetGuiResources.argtypes = [a.wt.HANDLE, a.wt.DWORD]
        def gdi_count():
            return a.user32.GetGuiResources(a.wt.HANDLE(-1), 0)
        initial = gdi_count()
        o = a.OverlayWindow(rect)
        try:
            o.prepare((1, 1, bytes([0,0,0,255])), 'stretch')
            o.show()
            assert o.painted and o.keep_top()
            assert a.gdi32.GetPixel(o.memory_dc, 16, 16) == 0
            baseline = gdi_count()
            for i in range(100):
                rgb = ((0, 255, 0), (0, 0, 0), (255, 16, 2))[i % 3]
                o.draw((1, 1, bytes([*rgb[::-1],255])), 'stretch')
                o._redraw()
                assert o.keep_top()
                assert a.gdi32.GetPixel(o.memory_dc, 16, 16) == int.from_bytes(bytes(rgb), 'little')
                assert a.window_band(o.hwnd) == band
            print('actual band', band, 'GDI objects',baseline,gdi_count())
            assert baseline >= 2 and gdi_count() <= baseline + 1
        finally:
            o.destroy()
        assert not a._paint_windows
        print('GDI before/after', initial, gdi_count())
        assert gdi_count() <= baseline - 2
        print('paint, redraw, affinity and teardown OK')

if __name__ == '__main__':
    main()
