# SPDX-License-Identifier: GPL-3.0-or-later
"""A fighter's motion list (motion_list.bin): which animation files each motion kind plays, and how.

Layout: u64 file kind hash, u64 id hash, u64 row count; per row: u64 motion kind hash, u64 game script hash, u16
flags, u8 blend frames, u8 animation count n, u32 size of the tail (28), n u64 animation file name hashes, n bytes
(padded to 4), then the tail: u64 expression, sound and effect script hashes, and 4 bytes (two transparency frames,
the frame from which the motion may be cut short, a no-interpolation flag).
"""
import struct

LOOP, MOVE = 0x2, 0x4


class MotionListError(Exception):
    pass


def read(data):
    """[{"kind", "flags", "blend", "animations": [file name hash], "cancel_frame"}]."""
    _kind, _ident, count = struct.unpack_from("<QQQ", data, 0)
    at = 24
    rows = []
    for _ in range(count):
        key, _game, flags, blend, n, tail = struct.unpack_from("<QQHBBI", data, at)
        if tail != 28:
            raise MotionListError("a motion list row with a tail of %d bytes (28 are read)" % tail)
        at += 24
        anims = list(struct.unpack_from("<%dQ" % n, data, at))
        at += 8 * n + (n + 3) // 4 * 4
        extra = data[at + 24:at + 28]
        at += 28
        rows.append({"kind": key, "flags": flags, "blend": blend, "animations": anims, "cancel_frame": extra[2]})
    if at != len(data):
        raise MotionListError("%d bytes left after the last row" % (len(data) - at))
    return rows
