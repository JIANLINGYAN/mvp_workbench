"""PNG decode/encode with the Python standard library only.

The kernel is deliberately dependency-free (``core/`` runs on a bare CPython),
but the visual-diff pipeline needs to read what the simulator and a reference
renderer produce. ``zlib`` is in the standard library, so PNG is the natural
format: RGB/RGBA 8-bit is a few hundred lines, and 16-bit / palette / grayscale
inputs are normalised to RGBA on the way in.

What is supported:

* colour types 0 (gray), 2 (RGB), 3 (palette), 4 (gray+alpha), 6 (RGBA)
* bit depths 1, 2, 4, 8, 16 (sub-byte depths are normalised to 8-bit)
* all five PNG filters (None / Sub / Up / Average / Paeth)
* non-interlaced images (Adam7 raises a clear error: convert with any image
  tool first - our own writer and headless Chrome never emit interlaced PNG)

The encoder always writes 8-bit RGBA with real deflate compression, so report
images stay small.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Iterable, Sequence

__all__ = ["Image", "PngError", "read_png", "write_png", "decode_png", "encode_png"]


class PngError(Exception):
    """Raised for a malformed or unsupported PNG."""


# ---------------------------------------------------------------------------
# Image
# ---------------------------------------------------------------------------


class Image:
    """An 8-bit RGBA raster: ``width * height * 4`` bytes, row-major."""

    __slots__ = ("width", "height", "pixels")

    def __init__(self, width: int, height: int, pixels: bytearray):
        if len(pixels) != width * height * 4:
            raise ValueError(
                f"pixel buffer is {len(pixels)} bytes, expected {width * height * 4}"
            )
        self.width = int(width)
        self.height = int(height)
        self.pixels = pixels

    # -- construction -------------------------------------------------------

    @classmethod
    def new(cls, width: int, height: int, rgba: Sequence[int] = (0, 0, 0, 255)) -> "Image":
        r, g, b, a = (list(rgba) + [255, 255, 255, 255])[:4]
        row = bytes((int(r), int(g), int(b), int(a)))
        return cls(width, height, bytearray(row * (width * height)))

    @classmethod
    def from_rgb(cls, width: int, height: int, rgb: bytes) -> "Image":
        """Build from tightly packed RGB (no alpha) - what many encoders emit."""
        if len(rgb) != width * height * 3:
            raise ValueError("rgb buffer size mismatch")
        out = bytearray(width * height * 4)
        out[0::4] = rgb[0::3]
        out[1::4] = rgb[1::3]
        out[2::4] = rgb[2::3]
        out[3::4] = b"\xff" * (width * height)
        return cls(width, height, out)

    # -- access -------------------------------------------------------------

    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    def pixel(self, x: int, y: int) -> tuple[int, int, int, int]:
        i = (y * self.width + x) * 4
        p = self.pixels
        return (p[i], p[i + 1], p[i + 2], p[i + 3])

    def set_pixel(self, x: int, y: int, rgba: Sequence[int]) -> None:
        i = (y * self.width + x) * 4
        p = self.pixels
        p[i] = int(rgba[0])
        p[i + 1] = int(rgba[1])
        p[i + 2] = int(rgba[2])
        p[i + 3] = int(rgba[3]) if len(rgba) > 3 else 255

    def crop(self, x: int, y: int, w: int, h: int) -> "Image":
        x = max(0, min(x, self.width))
        y = max(0, min(y, self.height))
        w = max(0, min(w, self.width - x))
        h = max(0, min(h, self.height - y))
        out = bytearray(w * h * 4)
        for row in range(h):
            src = ((y + row) * self.width + x) * 4
            dst = row * w * 4
            out[dst:dst + w * 4] = self.pixels[src:src + w * 4]
        return Image(w, h, out)

    def paste(self, other: "Image", x: int, y: int) -> None:
        """Opaque paste (alpha of ``other`` is ignored; caller blends)."""
        for row in range(other.height):
            ty = y + row
            if ty < 0 or ty >= self.height:
                continue
            left = max(0, x)
            right = min(self.width, x + other.width)
            if right <= left:
                continue
            src_off = ((row * other.width) + (left - x)) * 4
            dst_off = (ty * self.width + left) * 4
            n = (right - left) * 4
            self.pixels[dst_off:dst_off + n] = other.pixels[src_off:src_off + n]

    def fill_rect(self, x: int, y: int, w: int, h: int, rgba: Sequence[int]) -> None:
        r, g, b, a = (list(rgba) + [255, 255, 255, 255])[:4]
        left = max(0, x)
        right = min(self.width, x + w)
        if right <= left:
            return
        row = bytes((r, g, b, a)) * (right - left)
        for ty in range(max(0, y), min(self.height, y + h)):
            off = (ty * self.width + left) * 4
            self.pixels[off:off + len(row)] = row

    def resize_nearest(self, width: int, height: int) -> "Image":
        """Nearest-neighbour resize: exact for integer scaling, no blur."""
        if width == self.width and height == self.height:
            return Image(self.width, self.height, bytearray(self.pixels))
        out = bytearray(width * height * 4)
        src = self.pixels
        sw, sh = self.width, self.height
        for ty in range(height):
            sy = min(sh - 1, ty * sh // height)
            row = sy * sw * 4
            for tx in range(width):
                sx = min(sw - 1, tx * sw // width)
                si = row + sx * 4
                di = (ty * width + tx) * 4
                out[di:di + 4] = src[si:si + 4]
        return Image(width, height, out)

    def mean_rgb(self) -> tuple[float, float, float]:
        n = self.width * self.height
        if n == 0:
            return (0.0, 0.0, 0.0)
        p = self.pixels
        r = sum(p[0::4]) / n
        g = sum(p[1::4]) / n
        b = sum(p[2::4]) / n
        return (round(r, 3), round(g, 3), round(b, 3))

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Image({self.width}x{self.height})"


# ---------------------------------------------------------------------------
# decoder
# ---------------------------------------------------------------------------

_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unfilter(raw: bytes, width: int, height: int, bpp: int, stride: int) -> bytearray:
    """Reverse the per-scanline PNG filters. ``bpp`` is bytes per pixel."""
    out = bytearray(stride * height)
    pos = 0
    prev = bytearray(stride)
    for y in range(height):
        if pos >= len(raw):
            raise PngError(f"truncated image data at row {y}")
        ftype = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        if len(line) != stride:
            raise PngError(f"truncated scanline {y}")
        pos += stride
        if ftype == 0:
            pass
        elif ftype == 1:  # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up = prev[i]
                upleft = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, up, upleft)) & 0xFF
        else:
            raise PngError(f"unknown filter type {ftype} on row {y}")
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return out


def _unpack_bits(row: bytearray, width: int, depth: int) -> list[int]:
    """Expand 1/2/4-bit samples to 8-bit values (PNG scales to 0..255)."""
    per_byte = 8 // depth
    mask = (1 << depth) - 1
    scale = 255 // mask
    values: list[int] = []
    for byte in row:
        for slot in range(per_byte):
            shift = 8 - depth * (slot + 1)
            values.append(((byte >> shift) & mask) * scale)
            if len(values) == width:
                return values
    return values


def decode_png(data: bytes) -> Image:
    if not data.startswith(_SIGNATURE):
        raise PngError("not a PNG (bad signature)")
    pos = len(_SIGNATURE)
    ihdr = None
    palette = b""
    trns = b""
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if len(body) != length:
            raise PngError(f"truncated chunk {ctype!r}")
        pos += 12 + length  # length + type + data + crc
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif ctype == b"PLTE":
            palette = body
        elif ctype == b"tRNS":
            trns = body
        elif ctype == b"IDAT":
            idat += body
        elif ctype == b"IEND":
            break
    if ihdr is None:
        raise PngError("missing IHDR")
    width, height, depth, color, compression, filt, interlace = ihdr
    if compression != 0 or filt != 0:
        raise PngError("unsupported PNG compression/filter method")
    if interlace != 0:
        raise PngError(
            "interlaced (Adam7) PNG is not supported; re-save it non-interlaced"
        )
    if color not in _CHANNELS:
        raise PngError(f"unsupported colour type {color}")
    if depth not in (1, 2, 4, 8, 16):
        raise PngError(f"unsupported bit depth {depth}")

    channels = _CHANNELS[color]
    bits_per_pixel = channels * depth
    bpp = max(1, bits_per_pixel // 8)
    stride = (width * bits_per_pixel + 7) // 8
    raw = zlib.decompress(bytes(idat))
    plains = _unfilter(raw, width, height, bpp, stride)

    out = bytearray(width * height * 4)
    opaque = 255

    for y in range(height):
        line = plains[y * stride:(y + 1) * stride]
        base = y * width * 4
        if depth < 8:
            samples = _unpack_bits(bytearray(line), width, depth)
            if color == 0:
                for x, v in enumerate(samples):
                    i = base + x * 4
                    out[i] = out[i + 1] = out[i + 2] = v
                    out[i + 3] = opaque
            elif color == 3:
                for x, idx in enumerate(samples):
                    si = idx * 3
                    if idx * 3 + 2 >= len(palette):
                        raise PngError("palette index out of range")
                    i = base + x * 4
                    out[i:i + 3] = palette[si:si + 3]
                    out[i + 3] = trns[idx] if idx < len(trns) else 255
            else:  # pragma: no cover - sub-byte depth only exists for 0/3
                raise PngError("sub-byte depth with unsupported colour type")
            continue

        step = depth // 8
        if depth == 16:
            take = 2
        else:
            take = 1
        if color == 0:
            for x in range(width):
                i = base + x * 4
                v = line[x * take]
                out[i] = out[i + 1] = out[i + 2] = v
                out[i + 3] = opaque
        elif color == 4:
            for x in range(width):
                i = base + x * 4
                off = x * 2 * take
                v = line[off]
                out[i] = out[i + 1] = out[i + 2] = v
                out[i + 3] = line[off + take]
        elif color == 2:
            for x in range(width):
                i = base + x * 4
                off = x * 3 * take
                out[i] = line[off]
                out[i + 1] = line[off + take]
                out[i + 2] = line[off + 2 * take]
                out[i + 3] = opaque
        elif color == 3:
            for x in range(width):
                idx = line[x]
                si = idx * 3
                if si + 2 >= len(palette):
                    raise PngError("palette index out of range")
                i = base + x * 4
                out[i:i + 3] = palette[si:si + 3]
                out[i + 3] = trns[idx] if idx < len(trns) else 255
        else:  # colour type 6
            if step == 1:
                out[base:base + width * 4] = line[:width * 4]
            else:
                for x in range(width):
                    i = base + x * 4
                    off = x * 8
                    out[i] = line[off]
                    out[i + 1] = line[off + 2]
                    out[i + 2] = line[off + 4]
                    out[i + 3] = line[off + 6]
    return Image(width, height, out)


def read_png(path: str | Path) -> Image:
    return decode_png(Path(path).read_bytes())


# ---------------------------------------------------------------------------
# encoder
# ---------------------------------------------------------------------------


def encode_png(image: Image, compress_level: int = 6) -> bytes:
    width, height = image.width, image.height
    raw = bytearray(height * (width * 4 + 1))
    for y in range(height):
        dst = y * (width * 4 + 1)
        raw[dst] = 0  # filter: none (compression is left to zlib)
        src = y * width * 4
        raw[dst + 1:dst + 1 + width * 4] = image.pixels[src:src + width * 4]

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        _SIGNATURE
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), compress_level))
        + chunk(b"IEND", b"")
    )


def write_png(path: str | Path, image: Image, compress_level: int = 6) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(encode_png(image, compress_level))
    return target


def iter_samples(image: Image) -> Iterable[tuple[int, int, int, int, int, int]]:
    """Yield ``(x, y, r, g, b, a)`` for every pixel (slow path, rarely needed)."""
    for y in range(image.height):
        for x in range(image.width):
            r, g, b, a = image.pixel(x, y)
            yield (x, y, r, g, b, a)