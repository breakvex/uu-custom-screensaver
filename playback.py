"""Shared timing and placement for the native guard and Qt preview."""

from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate


SHIFT_PERIOD_MS = 60_000
SHIFT_OFFSETS = ((0, 0), (2, 0), (2, 2), (0, 2), (-2, 2), (-2, 0), (-2, -2), (0, -2), (2, -2))
SHIFT_MARGIN = 2


@dataclass(frozen=True)
class Playback:
    assets: tuple[str, ...]
    ends: tuple[int, ...]
    fit: str
    shift: bool

    @classmethod
    def from_settings(cls, entry):
        frames = entry["frames"] if entry["source"] != "still" else []
        if entry["source"] == "slideshow":
            delays = (entry["interval"] * 1000 for _ in frames)
        else:
            delays = (delay for _, delay in frames)
        return cls(tuple(asset for asset, _ in frames) or ((entry["asset"],) if entry["asset"] else ()),
                   tuple(accumulate(delays)), entry["fit"], entry["shift"])

    def sample(self, elapsed_ms):
        """Return a frame asset, physical offset and time until the next change."""
        frame = 0
        delay = None
        if len(self.assets) > 1:
            phase = elapsed_ms % self.ends[-1]
            frame = bisect_right(self.ends, phase)
            delay = self.ends[frame] - phase
        offset = (0, 0)
        if self.shift:
            step, phase = divmod(elapsed_ms, SHIFT_PERIOD_MS)
            offset = SHIFT_OFFSETS[step % len(SHIFT_OFFSETS)]
            shift_delay = SHIFT_PERIOD_MS - phase
            delay = shift_delay if delay is None else min(delay, shift_delay)
        return self.assets[frame], offset, delay


def image_rect(src_w, src_h, width, height, fit, shift=False, offset=(0, 0)):
    margin = SHIFT_MARGIN if shift else 0
    if fit == "stretch":
        draw_w, draw_h = width + 2 * margin, height + 2 * margin
    else:
        if fit == "contain":
            scale = min(max(1, width - 2 * margin) / src_w, max(1, height - 2 * margin) / src_h)
        else:
            scale = max((width + 2 * margin) / src_w, (height + 2 * margin) / src_h)
        draw_w, draw_h = max(1, round(src_w * scale)), max(1, round(src_h * scale))
    return ((width - draw_w) // 2 + offset[0], (height - draw_h) // 2 + offset[1], draw_w, draw_h)
