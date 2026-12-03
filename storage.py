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
BITMAP_HEADER = struct.Struct("<4sII")
ASSET_ID = re.compile(r"[a-f0-9]{64}")
DEFAULT_CONFIG = {"image": "", "asset": "", "fit": "cover", "enabled": True,
                  "auto_start": False, "monitors": {}}


def clean_config(data):
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({key: data[key] for key in cfg if key in data})
    cfg["fit"] = cfg["fit"] if cfg["fit"] in FIT_MODES else "cover"
    cfg["enabled"] = cfg["enabled"] is True
    for key in ("asset", "image"):
        if not isinstance(cfg[key], str):
            cfg[key] = ""
    monitors = cfg["monitors"]
    cfg["monitors"] = {
        key: {"asset": value.get("asset", ""), "image": value.get("image", ""),
              "fit": value.get("fit", "cover")}
        for key, value in monitors.items()
        if isinstance(value, dict)
        and all(isinstance(value.get(field, ""), str) for field in ("asset", "image", "fit"))
    } if isinstance(monitors, dict) else {}
    return cfg


def monitor_settings(cfg, monitor):
    entry = cfg["monitors"].get(monitor) or cfg
    return entry["asset"], entry["fit"] if entry["fit"] in FIT_MODES else "cover"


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


def write_json(path, data):
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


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
