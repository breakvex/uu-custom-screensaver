"""Shared configuration and the bounded bitmap format read by the agent."""

import hashlib
import json
import os
import re
import stat
import struct
import tempfile
import time
from pathlib import Path


APP_ID = "UUPrivacyScreensaver"
SHARED_DIR = Path(r"C:\ProgramData\UUPrivacyScreensaver")
FIT_MODES = ("cover", "contain", "stretch")
MAX_PIXELS = 16_000_000
MAX_EDGE = 8192
MAX_FRAMES = 300
MAX_SEQUENCE_PIXELS = 32_000_000
CONFIG_LIMIT = 512 * 1024
BITMAP_HEADER = struct.Struct("<4sII")
ASSET_ID = re.compile(r"[a-f0-9]{64}")
CONTENT_DEFAULTS = {
    "image": "", "asset": "", "fit": "cover", "frames": [], "source": "still",
    "interval": 5, "shift": False, "covered": True,
}


def clean_content(data):
    entry = {key: data.get(key, default) for key, default in CONTENT_DEFAULTS.items()}
    for key in ("asset", "image"):
        if not isinstance(entry[key], str):
            entry[key] = ""
    if entry["fit"] not in FIT_MODES:
        entry["fit"] = "cover"
    if entry["source"] not in ("still", "gif", "slideshow"):
        entry["source"] = "still"
    interval = entry["interval"]
    entry["interval"] = min(300, max(1, interval)) if type(interval) is int else 5
    entry["shift"] = entry["shift"] is True
    entry["covered"] = entry["covered"] is not False
    frames = entry["frames"]
    if not isinstance(frames, list) or len(frames) > MAX_FRAMES:
        raise ValueError("轮播帧列表无效")
    for frame in frames:
        if (not isinstance(frame, list) or len(frame) != 2 or not isinstance(frame[0], str)
                or not ASSET_ID.fullmatch(frame[0]) or type(frame[1]) is not int
                or not 40 <= frame[1] <= 600_000):
            raise ValueError("轮播帧或持续时间无效")
    return entry


def clean_config(data):
    cfg = clean_content(data)
    cfg["covered"] = True
    cfg["enabled"] = data.get("enabled", True) is True
    cfg["auto_start"] = data.get("auto_start", False) is True
    monitors = data.get("monitors", {})
    cfg["monitors"] = {
        key: clean_content(value)
        for key, value in monitors.items()
        if isinstance(value, dict)
    } if isinstance(monitors, dict) else {}
    return cfg


def monitor_settings(cfg, monitor):
    return cfg["monitors"].get(monitor, cfg)


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            for attempt in range(4):
                try:
                    temporary.replace(path)
                    return
                except PermissionError:
                    if attempt == 3:
                        raise
                    time.sleep(0.025)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def write_json(path, data, *, limit=None):
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if limit is not None and len(encoded) > limit:
        raise ValueError("配置文件过大")
    atomic_write(path, encoded)


def read_json(path, *, limit=64 * 1024):
    with open_local_file(path) as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("配置或状态文件过大")
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ValueError("配置或状态格式无效")
    return result


def open_local_file(path):
    """Reject redirected paths and verify the opened file agrees with its directory entry."""
    for parent in path.parents:
        if getattr(parent.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("数据目录包含重解析点")
    entry = path.lstat()
    if not stat.S_ISREG(entry.st_mode) or getattr(entry, "st_file_attributes", 0) & 0x400:
        raise ValueError("数据路径不是普通文件")
    stream = path.open("rb")
    if not os.path.samestat(entry, os.fstat(stream.fileno())):
        stream.close()
        raise ValueError("数据文件在打开时发生变化")
    return stream


def save_bitmap(directory, width, height, pixels):
    validate_bitmap(width, height, len(pixels))
    data = BITMAP_HEADER.pack(b"UUB1", width, height) + pixels
    asset = hashlib.sha256(data).hexdigest()
    path = directory / "bitmaps" / f"{asset}.bin"
    atomic_write(path, data)
    return asset


def read_bitmap(directory, asset):
    if not isinstance(asset, str) or not ASSET_ID.fullmatch(asset):
        raise ValueError("没有可用的缓存图片")
    with open_local_file(directory / "bitmaps" / f"{asset}.bin") as stream:
        header = stream.read(BITMAP_HEADER.size)
        if len(header) != BITMAP_HEADER.size:
            raise ValueError("缓存图片头不完整")
        magic, width, height = BITMAP_HEADER.unpack(header)
        size = width * height * 4
        if magic != b"UUB1":
            raise ValueError("缓存图片格式无效")
        validate_bitmap(width, height, size)
        pixels = stream.read(size + 1)
    if len(pixels) != size:
        raise ValueError("缓存图片长度无效")
    integrity = hashlib.sha256(header)
    integrity.update(pixels)
    if integrity.hexdigest() != asset:
        raise ValueError("缓存图片校验失败")
    return width, height, pixels


def validate_bitmap(width, height, size):
    if (not 0 < width <= MAX_EDGE or not 0 < height <= MAX_EDGE
            or width * height > MAX_PIXELS or size != width * height * 4):
        raise ValueError("缓存图片尺寸无效")
