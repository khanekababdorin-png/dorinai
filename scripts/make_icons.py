"""Generates the PWA icons (PNG) with the standard library only.
Design: dark burgundy background, gold ring, small gold diamond. Run: python scripts/make_icons.py"""
import math, struct, zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "server" / "static" / "icons"
BG = (74, 15, 32)
GOLD = (220, 197, 154)


def make(size):
    rows = []
    c = (size - 1) / 2
    r_out, r_in = size * 0.36, size * 0.31
    d = size * 0.11
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            dist = math.hypot(x - c, y - c)
            # anti-aliased ring
            a_ring = max(0.0, min(1.0, r_out - dist + 0.5)) * max(0.0, min(1.0, dist - r_in + 0.5))
            # diamond in the centre
            a_dia = max(0.0, min(1.0, d - (abs(x - c) + abs(y - c)) + 0.5))
            a = max(a_ring, a_dia)
            row += bytes(round(BG[i] * (1 - a) + GOLD[i] * a) for i in range(3))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    return png


OUT.mkdir(parents=True, exist_ok=True)
for s in (192, 512):
    (OUT / f"icon-{s}.png").write_bytes(make(s))
    print("wrote", OUT / f"icon-{s}.png")
