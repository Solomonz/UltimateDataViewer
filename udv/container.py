# SPDX-License-Identifier: GPL-3.0-or-later
"""The files the converter writes for the viewer: a 4-byte magic ("UDVM" model, "UDVA" animation, "UDVT" texture),
a u32 header length, a JSON header (padded with spaces so the data starts on a 16-byte boundary), then the data.
Header entries [offset, length] point into the data."""
import json
import os
import struct


class Blob:
    def __init__(self):
        self.parts = []
        self.size = 0

    def add(self, data, align=4):
        pad = -self.size % align
        if pad:
            self.parts.append(b"\0" * pad)
            self.size += pad
        at = self.size
        self.parts.append(bytes(data))
        self.size += len(data)
        return [at, len(data)]

    def bytes(self):
        return b"".join(self.parts)


def write(path, magic, header, blob=None):
    head = json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    head += b" " * (-(8 + len(head)) % 16)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp%d" % os.getpid()
    with open(tmp, "wb") as f:
        f.write(magic + struct.pack("<I", len(head)) + head)
        if blob is not None:
            f.write(blob.bytes())
    os.replace(tmp, path)


def read_header(path):
    with open(path, "rb") as f:
        magic = f.read(4)
        size = struct.unpack("<I", f.read(4))[0]
        return magic, json.loads(f.read(size))
