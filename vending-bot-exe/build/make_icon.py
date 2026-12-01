#!/usr/bin/env python3
"""Generate ``assets/icon.ico`` (multi-size) with no third-party libraries.

The mark is a small vending machine: dark slate rounded tile, blue body, a bright
product window and a green dispense slot.  Everything is drawn analytically with
4x4 supersampling so the edges stay clean at 16 px.
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "icon.ico"

BG = (18, 24, 35, 255)          # #121823
TILE = (76, 141, 255, 255)      # #4C8DFF accent
BODY = (36, 62, 103, 255)
GLASS = (232, 238, 245, 255)
PRODUCT = (76, 141, 255, 255)
SLOT = (53, 211, 154, 255)
SHADOW = (8, 12, 18, 255)


def _rounded_rect(x, y, x0, y0, x1, y1, r) -> bool:
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _circle(x, y, cx, cy, r) -> bool:
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _shade(x: float, y: float, size: float) -> tuple[int, int, int, int]:
    """Colour at a point in a 0..1 design space."""
    s = size
    # outer tile
    if _rounded_rect(x, y, 0.03 * s, 0.03 * s, 0.97 * s, 0.97 * s, 0.22 * s):
        if not _rounded_rect(x, y, 0.07 * s, 0.07 * s, 0.93 * s, 0.93 * s, 0.18 * s):
            return TILE  # thin accent ring
        colour = BG
        # machine body
        if _rounded_rect(x, y, 0.22 * s, 0.16 * s, 0.78 * s, 0.86 * s, 0.07 * s):
            colour = BODY
            # glass window
            if _rounded_rect(x, y, 0.29 * s, 0.23 * s, 0.71 * s, 0.53 * s, 0.04 * s):
                colour = GLASS
                # three products on two shelves
                for row_y in (0.27 * s, 0.40 * s):
                    for i in range(3):
                        cx = (0.38 + i * 0.12) * s
                        if _rounded_rect(x, y, cx - 0.035 * s, row_y, cx + 0.035 * s, row_y + 0.08 * s, 0.02 * s):
                            colour = PRODUCT
            # dispense slot
            if _rounded_rect(x, y, 0.31 * s, 0.62 * s, 0.69 * s, 0.71 * s, 0.035 * s):
                colour = SLOT
            # button column
            for i in range(3):
                cy = (0.63 + i * 0.075) * s
                if _circle(x, y, 0.735 * s, cy, 0.022 * s):
                    colour = TILE
        # soft ground shadow under the tile
        if _rounded_rect(x, y, 0.10 * s, 0.90 * s, 0.90 * s, 0.965 * s, 0.05 * s) and not _rounded_rect(
            x, y, 0.03 * s, 0.03 * s, 0.97 * s, 0.88 * s, 0.22 * s
        ):
            colour = SHADOW
        return colour
    return (0, 0, 0, 0)


def render(size: int, ss: int = 4) -> bytes:
    """Return raw RGBA rows for ``size`` px with supersampled coverage."""
    s = float(size)
    rows = bytearray()
    for py in range(size):
        rows.append(0)  # PNG filter type 0
        for px in range(size):
            r = g = b = a = 0
            for sy in range(ss):
                for sx in range(ss):
                    x = (px + (sx + 0.5) / ss) * (s / size)
                    y = (py + (sy + 0.5) / ss) * (s / size)
                    cr, cg, cb, ca = _shade(x, y, s)
                    r += cr * ca
                    g += cg * ca
                    b += cb * ca
                    a += ca
            n = ss * ss
            if a:
                rows += bytes((min(255, r // a), min(255, g // a), min(255, b // a), min(255, a // n)))
            else:
                rows += b"\x00\x00\x00\x00"
    return bytes(rows)


def png(size: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    raw = render(size)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def build(sizes=(16, 24, 32, 48, 64, 128, 256)) -> bytes:
    images = [(size, png(size)) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    payload = b""
    for size, data in images:
        entries += struct.pack(
            "<BBBBHHII",
            0 if size >= 256 else size,
            0 if size >= 256 else size,
            0,
            0,
            1,
            32,
            len(data),
            offset + len(payload),
        )
        payload += data
    return header + entries + payload


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = build()
    OUT.write_bytes(data)
    print(f"wrote {OUT} ({len(data):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
