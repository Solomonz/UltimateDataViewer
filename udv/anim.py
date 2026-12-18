# SPDX-License-Identifier: GPL-3.0-or-later
"""Decoding of animation tracks (the data inside a .nuanmb, read by ssbh.read_animation).

A track's flags: low byte the value type (1 transform, 2 UV transform, 3 float, 5 pattern index, 8 boolean,
9 vector4), next byte the storage (1 one value per frame, 2 or 5 one constant value, 4 compressed).

Compressed tracks: a 16-byte header {u16 4, u16 flags, u16 offset of the default value, u16 bits per frame, u32
offset of the bit stream, u32 frame count}, then one 16-byte range {f32 min, f32 max, u64 bits} per component, the
default value, then per frame, least significant bit first, each stored component (value = min + (max - min) * n /
(2^bits - 1); 0 bits: the default's). Transforms (components scale xyz, rotation xyz, translation xyz) also carry in
the header flags which parts are stored: bits 0-1 scale (1 three values, 2 none, 3 one value for all three axes),
bit 2 rotation, bit 3 translation; when rotation is stored one more bit per frame says w is negative (w comes from
x, y, z). UV transforms (scale u v, rotation, translation u v) choose their stored parts the same way. A transform
value is scale xyz, quaternion xyzw, translation xyz and a u32: whether the bone keeps its parent's scale out
("scale compensation").
"""
import math
import struct

TRANSFORM, UV_TRANSFORM, FLOAT, PATTERN_INDEX, BOOLEAN, VECTOR4 = 1, 2, 3, 5, 8, 9
DIRECT, CONSTANT_TRANSFORM, COMPRESSED, CONSTANT = 1, 2, 4, 5
COMPONENTS = {UV_TRANSFORM: 5, FLOAT: 1, VECTOR4: 4}


class TrackError(Exception):
    pass


def _bits(data, start, total_bits):
    return int.from_bytes(data[start:start + (total_bits + 7) // 8], "little")


def transform_track(data, flags, frame_count):
    """[(scale, quaternion, translation, compensate)] per frame (one entry for a constant track)."""
    storage = (flags >> 8) & 0xFF
    if storage in (CONSTANT, CONSTANT_TRANSFORM):
        v = struct.unpack_from("<10fI", data, 0)
        return [(v[0:3], v[3:7], v[7:10], v[10])]
    if storage == DIRECT:
        out = []
        for i in range(frame_count):
            v = struct.unpack_from("<10fI", data, i * 44)
            out.append((v[0:3], v[3:7], v[7:10], v[10]))
        return out
    if storage != COMPRESSED:
        raise TrackError("transform track storage %d is not read" % storage)
    _four, header_flags, default_at, bits_per_frame, stream_at, frames = struct.unpack_from("<HHHHII", data, 0)
    ranges = [struct.unpack_from("<ffQ", data, 16 + i * 16) for i in range(9)]
    d = struct.unpack_from("<10fI", data, default_at)
    scale_kind, has_rot, has_trans = header_flags & 3, (header_flags >> 2) & 1, (header_flags >> 3) & 1
    stored = ([0, 1, 2] if scale_kind == 1 else [0] if scale_kind == 3 else []) + \
             ([3, 4, 5] if has_rot else []) + ([6, 7, 8] if has_trans else [])
    stored = [(i, ranges[i][0], ranges[i][1], ranges[i][2], (1 << ranges[i][2]) - 1) for i in stored
              if ranges[i][2] > 0]
    if sum(s[3] for s in stored) + has_rot != bits_per_frame:
        raise TrackError("compressed transform: %d bits per frame stored, the header says %d"
                         % (sum(s[3] for s in stored) + has_rot, bits_per_frame))
    stream = _bits(data, stream_at, frames * bits_per_frame)
    mask = (1 << bits_per_frame) - 1
    out = []
    for f in range(frames):
        word = (stream >> (f * bits_per_frame)) & mask
        v = [d[0], d[1], d[2], d[3], d[4], d[5], d[7], d[8], d[9]]
        for i, lo, hi, n, top in stored:
            v[i] = lo + (hi - lo) * (word & top) / top
            word >>= n
        if scale_kind == 3:
            v[1] = v[2] = v[0]
        w = d[6]
        if has_rot:
            w = math.sqrt(max(0.0, 1.0 - v[3] * v[3] - v[4] * v[4] - v[5] * v[5]))
            if word & 1:
                w = -w
        out.append(((v[0], v[1], v[2]), (v[3], v[4], v[5], w), (v[6], v[7], v[8]), d[10]))
    return out


def boolean_track(data, flags, frame_count):
    storage = (flags >> 8) & 0xFF
    if storage in (CONSTANT, CONSTANT_TRANSFORM):
        return [bool(data[0])]
    if storage == DIRECT:
        return [bool(x) for x in data[:frame_count]]
    if storage != COMPRESSED:
        raise TrackError("boolean track storage %d is not read" % storage)
    _four, _flags, _default_at, bits_per_frame, stream_at, frames = struct.unpack_from("<HHHHII", data, 0)
    stream = _bits(data, stream_at, frames * bits_per_frame)
    return [bool((stream >> (f * bits_per_frame)) & 1) for f in range(frames)]


def value_track(data, flags, frame_count):
    """Float, vector4 and UV-transform tracks: [tuple of components] per frame."""
    vtype, storage = flags & 0xFF, (flags >> 8) & 0xFF
    k = COMPONENTS[vtype]
    if storage in (CONSTANT, CONSTANT_TRANSFORM):
        return [struct.unpack_from("<%df" % k, data, 0)]
    if storage == DIRECT:
        return [struct.unpack_from("<%df" % k, data, i * 4 * k) for i in range(frame_count)]
    if storage != COMPRESSED:
        raise TrackError("track storage %d is not read" % storage)
    _four, header_flags, default_at, bits_per_frame, stream_at, frames = struct.unpack_from("<HHHHII", data, 0)
    ranges = [struct.unpack_from("<ffQ", data, 16 + i * 16) for i in range(k)]
    default = struct.unpack_from("<%df" % k, data, default_at)
    stored = list(range(k))
    uniform = False
    if vtype == UV_TRANSFORM:
        # (scale u, scale v, rotation, translation u, translation v), parts chosen by the header flags as for
        # transforms: bits 0-1 scale (1 both, 2 none, 3 one value for both), bit 2 rotation, bit 3 translation
        scale_kind = header_flags & 3
        uniform = scale_kind == 3
        stored = (([0, 1] if scale_kind == 1 else [0] if uniform else []) + ([2] if header_flags & 4 else [])
                  + ([3, 4] if header_flags & 8 else []))
    stored = [(i, ranges[i][0], ranges[i][1], ranges[i][2], (1 << ranges[i][2]) - 1) for i in stored
              if ranges[i][2] > 0]
    if sum(s[3] for s in stored) != bits_per_frame:
        raise TrackError("compressed track: %d bits per frame stored, the header says %d"
                         % (sum(s[3] for s in stored), bits_per_frame))
    stream = _bits(data, stream_at, frames * bits_per_frame)
    mask = (1 << bits_per_frame) - 1
    out = []
    for f in range(frames):
        word = (stream >> (f * bits_per_frame)) & mask
        v = list(default)
        for i, lo, hi, n, top in stored:
            v[i] = lo + (hi - lo) * (word & top) / top
            word >>= n
        if uniform:
            v[1] = v[0]
        out.append(tuple(v))
    return out


def pattern_track(data, flags, frame_count):
    """Pattern index tracks (which cell of a texture sheet to show): [u32] per frame."""
    storage = (flags >> 8) & 0xFF
    if storage in (CONSTANT, CONSTANT_TRANSFORM):
        return [struct.unpack_from("<I", data, 0)[0]]
    if storage == DIRECT:
        return list(struct.unpack_from("<%dI" % frame_count, data, 0))
    raise TrackError("pattern index track storage %d is not read" % storage)


def decode(track):
    """A track's values per frame (or one value when constant), by its type; None for types not read."""
    vtype = track.flags & 0xFF
    if vtype == TRANSFORM:
        return transform_track(track.data, track.flags, track.frame_count)
    if vtype == BOOLEAN:
        return boolean_track(track.data, track.flags, track.frame_count)
    if vtype in COMPONENTS:
        return value_track(track.data, track.flags, track.frame_count)
    if vtype == PATTERN_INDEX:
        return pattern_track(track.data, track.flags, track.frame_count)
    return None
