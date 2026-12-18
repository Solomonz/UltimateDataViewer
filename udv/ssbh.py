# SPDX-License-Identifier: GPL-3.0-or-later
"""Readers for the game's native model and animation files (the "SSBH" family): skeleton (.nusktb), model
(.numdlb), materials (.numatb), mesh (.numshb) and animation (.nuanmb).

Common layout: "HBSS", a u64, 4 zero bytes, the format's magic at 0x10 and its version at 0x14, the data from 0x18.
Little endian. A pointer is a u64 counted from the pointer's own position (0: none); an array is a pointer and a
u64 count; a string is a pointer to a zero-terminated string; a byte buffer is a pointer and a u64 size.
"""
import struct


class FormatError(Exception):
    pass


class Buf:
    def __init__(self, data):
        self.d = data

    def u16(self, at):
        return struct.unpack_from("<H", self.d, at)[0]

    def u32(self, at):
        return struct.unpack_from("<I", self.d, at)[0]

    def i32(self, at):
        return struct.unpack_from("<i", self.d, at)[0]

    def u64(self, at):
        return struct.unpack_from("<Q", self.d, at)[0]

    def f32(self, at):
        return struct.unpack_from("<f", self.d, at)[0]

    def ptr(self, at):
        rel = self.u64(at)
        return None if rel == 0 else at + rel

    def string(self, at):
        p = self.ptr(at)
        if p is None:
            return None
        end = self.d.index(b"\0", p)
        return self.d[p:end].decode("utf-8", "replace")

    def array(self, at, size):
        """(absolute positions of the elements) of an array of elements `size` bytes long."""
        rel, count = struct.unpack_from("<QQ", self.d, at)
        if rel == 0 or count == 0:
            return []
        start = at + rel
        if start + count * size > len(self.d):
            raise FormatError("an array runs past the end of the file")
        return [start + i * size for i in range(count)]

    def blob(self, at):
        rel, size = struct.unpack_from("<QQ", self.d, at)
        if rel == 0:
            return b""
        return self.d[at + rel:at + rel + size]


def kind(data):
    """(magic, (major, minor)) of an SSBH file."""
    if len(data) < 0x18 or data[:4] != b"HBSS":
        raise FormatError("not one of the game's native model or animation files")
    return bytes(data[0x10:0x14]), struct.unpack_from("<HH", data, 0x14)


def _expect(data, magic, what):
    m, version = kind(data)
    if m != magic:
        raise FormatError("expected %s (%r), found %r" % (what, magic, m))
    return version


# ------------------------------------------------------------------ skeleton
def read_skeleton(data):
    """{"bones": [{"name", "parent", "flags"}], "world", "inv_world", "local", "inv_local": [16 floats per bone]}.
    Matrices are as stored: row major, translation in the fourth row (so, read column major, they are the usual
    column-vector matrices)."""
    _expect(data, b"LEKS", "a skeleton")
    b = Buf(data)
    at = 0x18
    bones = []
    for e in b.array(at, 16):
        _index, parent, flags = struct.unpack_from("<HhI", data, e + 8)
        bones.append({"name": b.string(e), "parent": parent, "flags": flags})
    out = {"bones": bones}
    for k, key in enumerate(("world", "inv_world", "local", "inv_local")):
        out[key] = [struct.unpack_from("<16f", data, p) for p in b.array(at + 16 + 16 * k, 64)]
    return out


# ------------------------------------------------------------------ model (which material each mesh object uses)
def read_model(data):
    _expect(data, b"LDOM", "a model description")
    b = Buf(data)
    at = 0x18
    return {"name": b.string(at), "skeleton": b.string(at + 8),
            "materials": [b.string(p) for p in b.array(at + 16, 8)], "animation": b.string(at + 32),
            "mesh": b.string(at + 40),
            "entries": [{"mesh": b.string(p), "subindex": b.u64(p + 8), "material": b.string(p + 16)}
                        for p in b.array(at + 48, 24)]}


# ------------------------------------------------------------------ materials
PARAM_FLOAT, PARAM_BOOL, PARAM_VECTOR, PARAM_STRING = 0x1, 0x2, 0x5, 0xB
PARAM_SAMPLER, PARAM_UV_TRANSFORM, PARAM_BLEND, PARAM_RASTERIZER = 0xE, 0x10, 0x11, 0x12

# parameter ids
TEXTURE0 = 0x5C               # Texture0..Texture15: 0x5C..0x6B
CUSTOM_VECTOR0 = 0x98         # CustomVector0..CustomVector19: 0x98..0xAB
BLEND_STATE0, RASTERIZER_STATE0 = 0x118, 0x123


def read_materials(data):
    """[{"label", "shader", "params": {id: value}}]. Values: float, bool, 4 floats, texture name, UV transform
    (5 floats), blend state {"src", "dst"}, rasterizer state {"fill", "cull", "depth_bias"}, sampler (raw bytes)."""
    _expect(data, b"LTAM", "a materials file")
    b = Buf(data)
    out = []
    for e in b.array(0x18, 32):
        params = {}
        for p in b.array(e + 8, 24):
            pid = b.u64(p)
            value_at = p + 8 + b.u64(p + 8)
            ptype = b.u64(p + 16)
            if ptype == PARAM_FLOAT:
                value = b.f32(value_at)
            elif ptype == PARAM_BOOL:
                value = bool(b.u32(value_at))
            elif ptype == PARAM_VECTOR:
                value = struct.unpack_from("<4f", data, value_at)
            elif ptype == PARAM_STRING:
                value = b.string(value_at)
            elif ptype == PARAM_UV_TRANSFORM:
                value = struct.unpack_from("<5f", data, value_at)
            elif ptype == PARAM_BLEND:
                src, _u2, dst = struct.unpack_from("<III", data, value_at)
                value = {"src": src, "dst": dst}
            elif ptype == PARAM_RASTERIZER:
                fill, cull, bias = struct.unpack_from("<IIf", data, value_at)
                value = {"fill": fill, "cull": cull, "depth_bias": bias}
            elif ptype == PARAM_SAMPLER:
                value = bytes(data[value_at:value_at + 56])
            else:
                continue
            params[pid] = value
        out.append({"label": b.string(e), "shader": b.string(e + 24), "params": params})
    return out


# ------------------------------------------------------------------ mesh
# attribute data types: bytes and struct format (mesh version 1.10's codes, then version 1.8's)
ATTRIBUTE_TYPES = {0: (12, "3f"), 2: (4, "4B"), 4: (16, "4f"), 5: (8, "4e"), 7: (8, "2f"), 8: (4, "2e"),
                   820: (12, "3f"), 1024: (4, "4B"), 1077: (8, "4e"), 1079: (8, "2f"), 1080: (4, "2e")}
# version 1.8 attributes carry no names: a usage and an index stand for the names later versions give
USAGE_NAMES = {0: ("Position0",), 1: ("Normal0",), 3: ("Tangent0",), 4: ("map1", "uvSet", "uvSet1", "uvSet2"),
               8: ("colorSet1", "colorSet2", "colorSet3", "colorSet4", "colorSet5", "colorSet6", "colorSet7")}


class MeshObject:
    __slots__ = ("name", "subindex", "parent_bone", "vertex_count", "index_count", "vertex_offsets", "strides",
                 "index_offset", "index_u32", "skinning", "sort_bias", "depth_write", "depth_test", "attributes",
                 "rigging", "bounds")


def read_mesh(data):
    """{"objects": [MeshObject], "vertex_buffers": [bytes], "index_buffer": bytes, "influence": struct format}. A
    MeshObject's attributes: [(name, usage, data type, buffer index, offset in the vertex)]; its rigging: [(bone
    name, influences bytes: (vertex, weight) pairs, as "influence" says: u32 and f32 in version 1.8, u16 and f32
    after)]. Versions 1.8 to 1.10 differ only in how attributes and influences are stored."""
    version = _expect(data, b"HSEM", "a mesh")
    if version not in ((1, 8), (1, 9), (1, 10)):
        raise FormatError("mesh version %d.%d is not read (1.8 to 1.10 are)" % version)
    b = Buf(data)
    at = 0x18
    objects = []
    for p in b.array(at + 112, 208):
        o = MeshObject()
        o.name = b.string(p)
        o.subindex = b.u64(p + 8)
        o.parent_bone = b.string(p + 16)
        o.vertex_count, o.index_count, _unk = struct.unpack_from("<3I", data, p + 24)
        o.vertex_offsets = struct.unpack_from("<4I", data, p + 36)
        o.strides = struct.unpack_from("<4I", data, p + 52)
        o.index_offset, _unk8, element_type, o.skinning = struct.unpack_from("<4I", data, p + 68)
        o.index_u32 = element_type == 1
        o.sort_bias = b.i32(p + 84)
        depth = b.u32(p + 88)
        o.depth_write = not (depth & 0xFF)
        o.depth_test = not ((depth >> 8) & 0xFF)
        o.bounds = struct.unpack_from("<4f", data, p + 92)               # bounding sphere: centre, radius
        o.attributes = []
        if version == (1, 8):
            for a in b.array(p + 192, 20):
                usage, dtype, buffer_index, offset, index = struct.unpack_from("<5I", data, a)
                names = USAGE_NAMES.get(usage, ())
                name = names[index] if index < len(names) else "usage%d_%d" % (usage, index)
                o.attributes.append((name, usage, dtype, buffer_index, offset))
        else:
            for a in b.array(p + 192, 48):
                usage, dtype, buffer_index, offset = struct.unpack_from("<4I", data, a)
                names = [b.string(n) for n in b.array(a + 32, 8)]
                o.attributes.append((names[0] if names else b.string(a + 24), usage, dtype, buffer_index, offset))
        o.rigging = []
        objects.append(o)
    rigging = {}
    for r in b.array(at + 184, 40):
        rigging[(b.string(r), b.u64(r + 8))] = [(b.string(x), b.blob(x + 8)) for x in b.array(r + 24, 24)]
    for o in objects:
        o.rigging = rigging.get((o.name, o.subindex), [])
    return {"objects": objects, "vertex_buffers": [b.blob(p) for p in b.array(at + 152, 16)],
            "index_buffer": b.blob(at + 168), "influence": "<If" if version == (1, 8) else "<Hf"}


def attribute_values(mesh, o, name):
    """The values of one vertex attribute of a mesh object ("Position0", "Normal0", "map1"...), or None."""
    for aname, _usage, dtype, buffer_index, offset in o.attributes:
        if aname != name:
            continue
        if dtype not in ATTRIBUTE_TYPES:
            raise FormatError("attribute %s of %s has data type %d, which is not read" % (name, o.name, dtype))
        size, fmt = ATTRIBUTE_TYPES[dtype]
        buf = mesh["vertex_buffers"][buffer_index]
        base, stride = o.vertex_offsets[buffer_index], o.strides[buffer_index]
        f = struct.Struct("<" + fmt)
        return [f.unpack_from(buf, base + i * stride + offset) for i in range(o.vertex_count)]
    return None


def indices(mesh, o):
    fmt = "<%d%s" % (o.index_count, "I" if o.index_u32 else "H")
    return struct.unpack_from(fmt, mesh["index_buffer"], o.index_offset)


# ------------------------------------------------------------------ animation
GROUP_TRANSFORM, GROUP_VISIBILITY, GROUP_MATERIAL, GROUP_CAMERA = 1, 2, 4, 5


class Track:
    __slots__ = ("name", "flags", "frame_count", "transform_flags", "data")

    def __init__(self, name, flags, frame_count, transform_flags, data):
        self.name, self.flags, self.frame_count, self.transform_flags, self.data = (
            name, flags, frame_count, transform_flags, data)


def read_animation(data):
    """{"name", "frames", "groups": [(group type, [(node name, [Track])])]}."""
    _expect(data, b"MINA", "an animation")
    b = Buf(data)
    at = 0x18
    final_frame = b.f32(at)
    buffer = b.blob(at + 32)
    groups = []
    for g in b.array(at + 16, 24):
        nodes = []
        for n in b.array(g + 8, 24):
            tracks = []
            for t in b.array(n + 8, 32):
                flags, frame_count, transform_flags, offset = struct.unpack_from("<4I", data, t + 8)
                size = b.u64(t + 24)
                tracks.append(Track(b.string(t), flags, frame_count, transform_flags,
                                    buffer[offset:offset + size]))
            nodes.append((b.string(n), tracks))
        groups.append((b.u64(g), nodes))
    return {"name": b.string(at + 8), "frames": int(round(final_frame)) + 1, "groups": groups}
