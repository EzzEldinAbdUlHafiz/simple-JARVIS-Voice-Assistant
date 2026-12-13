"""Generate assets/jarvis.ico — the JARVIS HUD ring as a Windows icon.

Pure standard library: draws a 256x256 icon (dark rounded square, blue
state ring, green centre dot — matching the HUD) with 2x supersampling
for smooth edges, then writes a 32-bit BMP-based .ico file that
PyInstaller and Windows Explorer both accept.

Run from the project root:

    .venv\\Scripts\\python.exe packaging\\make_icon.py
"""

import struct
import zlib
from pathlib import Path

SIZE = 256          # final icon size in pixels
SS = 2              # supersampling factor for anti-aliasing
OUT = Path(__file__).resolve().parent.parent / "assets" / "jarvis.ico"

# Colours (r, g, b).
BG = (11, 18, 32)        # #0b1220  dark background
RING = (59, 130, 246)    # #3b82f6  HUD listening blue
DOT = (16, 185, 129)     # #10b981  HUD speaking green
BORDER = (31, 41, 55)    # #1f2937  subtle border


def _blend(base, top, alpha):
    """Alpha-blend colour ``top`` over ``base`` (alpha 0..1)."""
    return tuple(
        round(base[i] * (1 - alpha) + top[i] * alpha) for i in range(3)
    )


def _corner_distance(x, y, radius, corner):
    """Distance to the rounded-square corner centre, 0 inside the square."""
    cx = corner if x < corner else SIZE - corner if x > SIZE - corner else x
    cy = corner if y < corner else SIZE - corner if y > SIZE - corner else y
    return ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5


def _pixel_rgba(px, py):
    """Return (r, g, b, a) for one final-image pixel, supersampled."""
    r = g = b = a = 0.0
    samples = SS * SS
    for sx in range(SS):
        for sy in range(SS):
            x = px + (sx + 0.5) / SS
            y = py + (sy + 0.5) / SS

            # Background rounded square, 2 px anti-aliased edge.
            corner = 48
            d = _corner_distance(x, y, SIZE, corner)
            bg_a = max(0.0, min(1.0, corner - d + 2.0)) if d > corner else 1.0
            if bg_a <= 0.0:
                continue

            # Border: 2 px band just inside the edge.
            col = BG
            if corner - d < 3.0:
                col = BORDER

            # State ring: outer 96, inner 66, centre (128, 124).
            dc = ((x - 128) ** 2 + (y - 124) ** 2) ** 0.5
            ring_a = 1.0 if 66.0 <= dc <= 94.0 else 0.0
            if 64.0 < dc < 66.0:
                ring_a = (dc - 64.0) / 2.0
            elif 94.0 < dc < 96.0:
                ring_a = (96.0 - dc) / 2.0
            if ring_a > 0.0:
                col = _blend(col, RING, ring_a)

            # Centre dot, radius 20.
            dd = ((x - 128) ** 2 + (y - 124) ** 2) ** 0.5
            dot_a = 1.0 if dd <= 18.0 else (20.0 - dd) / 2.0 if dd < 20.0 else 0.0
            if dot_a > 0.0:
                col = _blend(col, DOT, dot_a)

            r += col[0] * bg_a
            g += col[1] * bg_a
            b += col[2] * bg_a
            a += bg_a
    return (
        round(r / samples),
        round(g / samples),
        round(b / samples),
        round(255 * a / samples),
    )


def _build_png():
    """Return PNG bytes for the icon image (RGBA, no filter)."""
    rows = []
    for py in range(SIZE):
        row = bytearray(b"\x00")  # filter type 0
        for px in range(SIZE):
            row.extend(_pixel_rgba(px, py))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        payload = tag + data
        return (
            struct.pack(">I", len(data))
            + payload
            + struct.pack(">I", zlib.crc32(payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def _png_to_ico(png: bytes) -> bytes:
    """Wrap one PNG in a 256x256 BMP-style .ico container."""
    # BITMAPINFOHEADER for the AND/XOR masks is not needed: entry 0x00/0x00
    # means 256x256 and a PNG payload is valid per the Vista+ icon format.
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack(
        "<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22
    )
    return header + entry + png


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(_png_to_ico(_build_png()))
    print(f"Icon written: {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
