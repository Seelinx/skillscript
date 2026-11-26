"""提供 GPT Image Gen 测试共用的 CLI 调用和合成 PNG 样图。"""

import struct
import subprocess
import sys
import zlib

import pytest


@pytest.fixture
def image_cli(repo_root):
    """在独立进程中运行实际 CLI，供测试检查退出码、stdout 和 stderr。"""
    script = repo_root / "skills/gpt-image-gen/scripts/gpt_image.py"

    def run(*arguments, env=None, timeout=20):
        return subprocess.run(
            [sys.executable, str(script), *map(str, arguments)],
            cwd=script.parents[1],
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=timeout,
        )

    return run


@pytest.fixture
def reference_png():
    """在内存中生成红色方块和蓝色背景，用于传输与视觉测试。"""
    width = height = 192
    blue = bytes((20, 65, 210))
    red = bytes((220, 35, 30))
    # 每行开头的 0 是 PNG 的无滤波（None）标记，其后依次是 RGB 像素。
    rows = [b"\0" + (blue * 48 + red * 96 + blue * 48 if 48 <= row < 144 else blue * width) for row in range(height)]

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + chunk(b"IEND", b"")
    )
