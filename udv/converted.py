# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading back what `udv convert` wrote (for the commands that work from it: flow, flat) and posing it in Python:
the same skinning the viewer does on the GPU."""
import json
import os
import struct
from array import array


def load_fighter(output, fighter):
    path = os.path.join(output, fighter, "fighter.json")
    if not os.path.exists(path):
        raise SystemExit("udv: %s is not converted yet: run `python -m udv convert %s` first" % (fighter, fighter))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Container:
    def __init__(self, path):
        with open(path, "rb") as f:
            data = f.read()
        self.magic = data[:4]
        n = struct.unpack_from("<I", data, 4)[0]
        self.header = json.loads(data[8:8 + n])
        self.data = memoryview(data)[8 + n:]

    def array(self, ref, code):
        a = array(code)
        a.frombytes(bytes(self.data[ref[0]:ref[0] + ref[1]]))
        return a


# ------------------------------------------------------------------ matrices: 16 floats, column-major, column vectors
def compose(s, q, t):
    x, y, z, w = q
    return [(1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + w * z) * s[0], 2 * (x * z - w * y) * s[0], 0.0,
            2 * (x * y - w * z) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + w * x) * s[1], 0.0,
            2 * (x * z + w * y) * s[2], 2 * (y * z - w * x) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0.0,
            t[0], t[1], t[2], 1.0]


def multiply(a, b):
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


class Model:
    def __init__(self, path):
        self.c = Container(path)
        h = self.c.header
        self.bones = [b["name"] for b in h["skeleton"]]
        self.parents = [b["parent"] for b in h["skeleton"]]
        self.local = [b["local"] for b in h["skeleton"]]
        self.inv_world = [b["inv_world"] for b in h["skeleton"]]
        self.objects = h["objects"]
        self.materials = h["materials"]
        self.order = []
        seen = set()

        def visit(i):
            if i in seen:
                return
            seen.add(i)
            if self.parents[i] >= 0:
                visit(self.parents[i])
            self.order.append(i)
        for i in range(len(self.bones)):
            visit(i)
        self._arrays = {}

    def arrays(self, o):
        key = o["name"], o["subindex"]
        if key not in self._arrays:
            self._arrays[key] = (self.c.array(o["position"], "f"), self.c.array(o["joints"], "H"),
                                 self.c.array(o["weights"], "f"),
                                 self.c.array(o["index"], "I" if o["index_type"] == "u32" else "H"))
        return self._arrays[key]

    def skin(self, anim, frame, root_motion=False):
        """Skinning matrices (3 rows of 4 per bone, then the identity slot) for an animation frame."""
        tracks = anim.tracks_at(frame) if anim else {}
        world, scales = [None] * len(self.bones), [None] * len(self.bones)
        for i in self.order:
            name, p = self.bones[i], self.parents[i]
            t = tracks.get(name)
            if t:
                v, compensate = t
                tr = (0.0, 0.0, 0.0) if name == "Trans" and not root_motion else v[7:10]
                local = compose(v[0:3], v[3:7], tr)
                scales[i] = v[0:3]
                if p >= 0 and compensate and scales[p]:
                    for c in range(3):
                        for r in range(3):
                            local[c * 4 + r] /= scales[p][r]
            else:
                local = list(self.local[i])
            world[i] = multiply(world[p], local) if p >= 0 else local
        rows = []
        for i in range(len(self.bones)):
            m = multiply(world[i], self.inv_world[i])
            rows.append((m[0], m[4], m[8], m[12], m[1], m[5], m[9], m[13], m[2], m[6], m[10], m[14]))
        rows.append((1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0))
        return rows


def skinned_positions(model, o, rows):
    pos, joints, weights, _ = model.arrays(o)
    out = []
    for v in range(len(pos) // 3):
        x, y, z = pos[3 * v], pos[3 * v + 1], pos[3 * v + 2]
        ox = oy = oz = 0.0
        for k in range(4):
            w = weights[4 * v + k]
            if w:
                m = rows[joints[4 * v + k]]
                ox += w * (m[0] * x + m[1] * y + m[2] * z + m[3])
                oy += w * (m[4] * x + m[5] * y + m[6] * z + m[7])
                oz += w * (m[8] * x + m[9] * y + m[10] * z + m[11])
        out.append((ox, oy, oz))
    return out


class Anim:
    def __init__(self, path):
        self.c = Container(path)
        h = self.c.header
        self.name, self.frames, self.stepped = h["name"], h["frames"], h["stepped"]
        self.segments, self.visibility, self.materials = h["segments"], h["visibility"], h["materials"]
        self.bones = []
        for b in h["bones"]:
            data = self.c.array(b["data"], "f") if "data" in b else None
            self.bones.append((b["name"], b["compensate"], b.get("const"), data))

    def tracks_at(self, frame):
        f = min(max(frame, 0), self.frames - 1)
        return {name: (const if data is None else data[f * 10:f * 10 + 10], compensate)
                for name, compensate, const, data in self.bones}

    def visible_at(self, frame):
        f = min(frame, self.frames - 1)
        out = {}
        for v in self.visibility:
            for start, n, value in v["runs"]:
                if start <= f < start + n:
                    out[v["name"]] = value
                    break
            else:
                out[v["name"]] = v["runs"][-1][2]
        return out


def combined_segments(anims):
    """Runs of frames that look the same across an animation and the props played with it: [start, length, id]."""
    main = anims[0]
    if len(anims) == 1:
        return main.segments

    def seg(a, f):
        for i, (start, n, _) in enumerate(a.segments):
            if start <= f < start + n:
                return i
        return len(a.segments) - 1

    ids, segs = {}, []
    for f in range(main.frames):
        key = tuple((a.segments[seg(a, min(f, a.frames - 1))][2] if a.stepped else ("f", min(f, a.frames - 1)))
                    for a in anims)
        sid = ids.setdefault(key, len(ids))
        if segs and segs[-1][2] == sid:
            segs[-1][1] += 1
        else:
            segs.append([f, 1, sid])
    return segs
