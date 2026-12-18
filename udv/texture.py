# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's textures (.nutexb): image data in the console GPU's block-linear layout, then a 0xB0-byte footer
(16 mip sizes, " XNT", a 64-byte name, width, height, depth, format (u16), mip count, alignment, array count, data
size, " XET" and a version).

Only the first mip level of the first layer is turned into plain (linear) rows of pixels or 4x4 blocks: the
viewer gives compressed blocks to the GPU as they are.
"""
import io
import struct

FOOTER = 0xB0

# format: (name, pixels per block side, bytes per block, sRGB)
FORMATS = {
    0x0100: ("r8", 1, 1, False), 0x0400: ("rgba8", 1, 4, False), 0x0405: ("rgba8", 1, 4, True),
    0x0450: ("bgra8", 1, 4, False), 0x0455: ("bgra8", 1, 4, True), 0x0434: ("rgba32f", 1, 16, False),
    0x0480: ("bc1", 4, 8, False), 0x0485: ("bc1", 4, 8, True), 0x0490: ("bc2", 4, 16, False),
    0x0495: ("bc2", 4, 16, True), 0x04A0: ("bc3", 4, 16, False), 0x04A5: ("bc3", 4, 16, True),
    0x0180: ("bc4", 4, 8, False), 0x0185: ("bc4s", 4, 8, False), 0x0280: ("bc5", 4, 16, False),
    0x0285: ("bc5s", 4, 16, False), 0x04D7: ("bc6u", 4, 16, False), 0x04D8: ("bc6s", 4, 16, False),
    0x04E0: ("bc7", 4, 16, False), 0x04E5: ("bc7", 4, 16, True),
}


class TextureError(Exception):
    pass


def read_footer(data):
    if len(data) < FOOTER:
        raise TextureError("too short to be a texture")
    f = data[-FOOTER:]
    if f[0x40:0x44] != b" XNT" or f[0xA8:0xAC] != b" XET":
        raise TextureError("not one of the game's textures")
    name = f[0x44:0x84].split(b"\0")[0].decode("ascii", "replace")
    width, height, depth, fmt, _unk, mips, _align, layers, size = struct.unpack_from("<IIIHHIIIII", f, 0x84)[:9]
    return {"name": name, "width": width, "height": height, "depth": depth, "format": fmt, "mips": mips,
            "layers": layers, "size": size, "mip_sizes": struct.unpack_from("<16I", f, 0)[:mips]}


def block_height(rows):
    """GOBs per block (1-16) the console uses for the first mip of a surface `rows` rows (of pixels or blocks) high."""
    h = rows + rows // 2
    return 16 if h >= 128 else 8 if h >= 64 else 4 if h >= 32 else 2 if h >= 16 else 1


def deswizzle(src, width_bytes, rows, bh):
    """Block-linear -> linear. A GOB is 64 bytes x 8 rows (512 bytes); a block is `bh` GOBs stacked vertically;
    blocks run left to right, then down."""
    gobs_across = (width_bytes + 63) // 64
    rows_per_block = 8 * bh
    block_size = 512 * bh
    need = gobs_across * ((rows + rows_per_block - 1) // rows_per_block) * block_size
    if len(src) < need:
        raise TextureError("texture data is %d bytes, its first level needs %d" % (len(src), need))
    out = bytearray(width_bytes * rows)
    for y in range(rows):
        row_base = ((y // rows_per_block) * gobs_across * block_size + ((y % rows_per_block) // 8) * 512
                    + ((y % 8) // 2) * 64 + (y % 2) * 16)
        o = y * width_bytes
        for x in range(0, width_bytes, 16):
            a = row_base + (x // 64) * block_size + ((x % 64) // 32) * 256 + ((x % 32) // 16) * 32
            n = min(16, width_bytes - x)
            out[o + x:o + x + n] = src[a:a + n]
    return bytes(out)


def first_level(data):
    """(info, linear bytes of mip 0, layer 0). For rgba-like formats: rows of pixels (bgra8 swapped to rgba8);
    for block formats: rows of 4x4 blocks."""
    info = read_footer(data)
    if info["format"] not in FORMATS:
        raise TextureError("texture format 0x%04x is not read" % info["format"])
    if info["depth"] > 1:
        raise TextureError("3D textures are not read")
    kind, side, block_bytes, srgb = FORMATS[info["format"]]
    across = (info["width"] + side - 1) // side
    rows = (info["height"] + side - 1) // side
    linear = deswizzle(data, across * block_bytes, rows, block_height(rows))
    if kind == "bgra8":
        b = bytearray(linear)
        b[0::4], b[2::4] = linear[2::4], linear[0::4]
        linear, kind = bytes(b), "rgba8"
    info.update({"kind": kind, "srgb": srgb, "block_side": side, "block_bytes": block_bytes})
    return info, linear


def to_pillow(info, linear):
    """A Pillow image of a decoded texture (needs Pillow; for formats Pillow reads)."""
    from PIL import Image
    w, h, kind = info["width"], info["height"], info["kind"]
    if kind == "rgba8":
        return Image.frombytes("RGBA", (w, h), linear)
    dxgi = {"bc1": 71, "bc2": 74, "bc3": 77, "bc4": 80, "bc5": 83, "bc7": 98}.get(kind)
    if dxgi is None:
        raise TextureError("%s textures are not decoded here" % kind)
    header = struct.pack("<4sII II II I 44x", b"DDS ", 124, 0x81007, h, w, len(linear), 0, 1)
    header += struct.pack("<II4sIIIII", 32, 4, b"DX10", 0, 0, 0, 0, 0) + struct.pack("<IIIII", 0x1000, 0, 0, 0, 0)
    header += struct.pack("<IIIII", dxgi, 3, 0, 1, 0)
    return Image.open(io.BytesIO(header + linear)).convert("RGBA")
