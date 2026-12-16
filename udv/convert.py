"""Turn a fighter's files into what the viewer reads, under <output>/<fighter>/:

  fighter.json             costumes, models, animations (with titles, groups and the motion list's loop/cancel data)
  models/<id>.udvm         a model: skeleton, mesh objects (vertex arrays), materials, the textures they use
  textures/<id>.udvt       the first level of a texture, as linear rows of pixels or compressed blocks
  anims/<model>/<name>.udva  an animation: per-frame bone transforms, mesh visibility, material values, and the
                           runs of identical frames ("segments") the sprite flow is made of

Props and other separate models of a fighter ("articles") are found as the model folders of its load groups. Their
folder names are not stored, so a few likely names are tried; each is paired with its animation folder by the
bones they share, and with its other costumes by the files they hold.
"""
import hashlib
import json
import os
import struct
from array import array
from collections import defaultdict
from multiprocessing import Pool

from . import anim, container, fighters, labels, motionlist, ssbh, texture
from .hashing import hash40, hex40
from .naming import animation_file_name

FORMAT = 1
STATIC_BONE = -1                      # mesh objects not bound to any bone: given the identity (the viewer's last slot)
ARTICLE_WORDS = (
    "weapon", "normal_weapon", "sword", "shield", "bow", "arrow", "bullet", "missile", "bomb", "fireball", "fire",
    "breath", "entry", "food", "panel", "parachute", "rescue", "octopus", "oil", "mantle", "pump", "pumpwater",
    "dokan", "boomerang", "bowarrow", "hookshot", "beam", "laser", "blaster", "illusion", "kaminari", "dengeki",
    "dengekidama", "cloud", "star", "warpstar", "hat", "cape", "clown", "parasol", "kinopio", "daikon", "yoyo",
    "pkfire", "pkthunder", "pkflash", "pkstarstorm", "net", "hammer", "gordo", "missile", "cshot", "gbeam",
    "supermissile", "wire", "sunburst", "ray", "gun", "ink", "roller", "brush", "bucket", "tico", "pikmin",
    "plate", "rope", "chain", "whip", "axe", "cross", "holywater", "book", "thunder", "wind", "magic", "spirit",
    "arwing", "landmaster", "reflector", "shuriken", "kunai", "flag", "ball", "egg", "spikeball", "cypher",
    "stick", "box", "crate", "car", "kart", "bike", "horse", "dragon", "ghost", "fairy", "clay", "smoke", "camera",
    "fish", "friedprawns", "sausage", "steak",
)


# ------------------------------------------------------------------ folders
class Folder:
    """The files of one folder of a load group, by name hash; missing files come from `fallback`."""

    def __init__(self, arc, refs, fallback=None):
        self.arc = arc
        self.by_name = {r.name: r for r in refs}
        self.fallback = fallback

    def has(self, name):
        return hash40(name) in self.by_name or (self.fallback is not None and self.fallback.has(name))

    def get(self, name):
        r = self.by_name.get(hash40(name))
        if r is not None:
            return self.arc.read_index(r.index)
        return self.fallback.get(name) if self.fallback is not None else None

    def refs(self):
        return list(self.by_name.values())

    def where(self, name):
        """Where a file's data is in data.arc (the same for files that share their data), or None."""
        r = self.by_name.get(hash40(name))
        if r is not None:
            return self.arc.where(r.index)[:2]
        return self.fallback.where(name) if self.fallback is not None else None


def by_parent(refs):
    out = defaultdict(list)
    for r in refs:
        out[r.parent].append(r)
    return out


# ------------------------------------------------------------------ textures
class TextureStore:
    def __init__(self, arc, out):
        self.arc, self.out = arc, out
        self.meta = {}

    def add(self, name, folder):
        """Texture id of the texture a material names, written out once; None if it cannot be read."""
        if name.startswith("/"):
            data = self.arc.get(name[1:].lower() + ".nutexb")
        else:
            data = folder.get(name.lower() + ".nutexb")
        if data is None:
            return None
        tid = hashlib.sha1(data).hexdigest()[:16]
        if tid not in self.meta:
            path = os.path.join(self.out, "textures", tid + ".udvt")
            try:
                info, linear = texture.first_level(data)
            except texture.TextureError:
                self.meta[tid] = None
                return None
            meta = {"name": info["name"], "width": info["width"], "height": info["height"], "kind": info["kind"],
                    "srgb": info["srgb"]}
            if not os.path.exists(path):
                blob = container.Blob()
                meta_file = dict(meta, data=blob.add(linear))
                container.write(path, b"UDVT", meta_file, blob)
            self.meta[tid] = meta
        return tid if self.meta[tid] else None


# ------------------------------------------------------------------ models
VECTOR_NAMES = {**{0x98 + i: "CustomVector%d" % i for i in range(20)},
                **{0x13B + i - 20: "CustomVector%d" % i for i in range(20, 64)}}
FLOAT_NAMES = {0xC0 + i: "CustomFloat%d" % i for i in range(20)}
BOOL_NAMES = {0xE8 + i: "CustomBoolean%d" % i for i in range(20)}


def short_name(object_name):
    """A mesh object's name as visibility tracks name it: "Mario_Blink_VIS_O_OBJShape" -> "Mario_Blink"."""
    n = object_name[:-5] if object_name.endswith("Shape") else object_name
    return n.split("_VIS_")[0]


def _transform_point(m, x, y, z):
    return (x * m[0] + y * m[4] + z * m[8] + m[12], x * m[1] + y * m[5] + z * m[9] + m[13],
            x * m[2] + y * m[6] + z * m[10] + m[14])


def _transform_dir(m, x, y, z):
    v = (x * m[0] + y * m[4] + z * m[8], x * m[1] + y * m[5] + z * m[9], x * m[2] + y * m[6] + z * m[10])
    n = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) ** 0.5 or 1.0
    return v[0] / n, v[1] / n, v[2] / n


def build_model(folder, store):
    """(header, blob) of one model folder."""
    skel = ssbh.read_skeleton(folder.get("model.nusktb"))
    modl = ssbh.read_model(folder.get("model.numdlb"))
    mats = ssbh.read_materials(folder.get("model.numatb"))
    mesh = ssbh.read_mesh(folder.get("model.numshb"))
    bone_names = [b["name"] for b in skel["bones"]]
    bone_index = {n: i for i, n in enumerate(bone_names)}
    static_slot = len(bone_names)
    blob = container.Blob()
    material_of = {(e["mesh"], e["subindex"]): e["material"] for e in modl["entries"]}

    materials = {}
    for m in mats:
        p = m["params"]
        tex = {}
        for pid in range(ssbh.TEXTURE0, ssbh.TEXTURE0 + 16):
            v = p.get(pid)
            if isinstance(v, str) and v and not v.startswith("#"):
                tid = store.add(v, folder)
                if tid:
                    tex["Texture%d" % (pid - ssbh.TEXTURE0)] = tid
        params = {}
        for pid, v in p.items():
            if pid in VECTOR_NAMES and isinstance(v, tuple) and len(v) == 4:
                params[VECTOR_NAMES[pid]] = [round(x, 6) for x in v]
            elif pid in FLOAT_NAMES and isinstance(v, float):
                params[FLOAT_NAMES[pid]] = round(v, 6)
            elif pid in BOOL_NAMES and isinstance(v, bool):
                params[BOOL_NAMES[pid]] = v
        materials[m["label"]] = {"shader": m["shader"], "textures": tex, "params": params,
                                 "blend": p.get(ssbh.BLEND_STATE0), "rasterizer": p.get(ssbh.RASTERIZER_STATE0)}

    objects = []
    for o in mesh["objects"]:
        label = material_of.get((o.name, o.subindex))
        if label is None or label not in materials:
            continue
        n = o.vertex_count
        pos = ssbh.attribute_values(mesh, o, "Position0")
        if pos is None:
            continue
        nrm = ssbh.attribute_values(mesh, o, "Normal0")
        uv0 = ssbh.attribute_values(mesh, o, "map1")
        uv1 = ssbh.attribute_values(mesh, o, "uvSet")
        if uv0 is None:
            uv0, uv1 = uv1, None
        color = ssbh.attribute_values(mesh, o, "colorSet1")
        joints = array("H", bytes(8 * n))
        weights = array("f", bytes(16 * n))
        positions = array("f")
        normals = array("f")
        bound = None
        if o.rigging:
            influences = [[] for _ in range(n)]
            size = struct.calcsize(mesh["influence"])
            named = [bone_index[b] for b, _ in o.rigging if b in bone_index]
            for bone, data in o.rigging:
                bi = bone_index.get(bone)
                if bi is None:
                    continue
                # (only whole pairs: some effect meshes name a bone but carry no weights)
                for vi, w in struct.iter_unpack(mesh["influence"], data[:len(data) - len(data) % size]):
                    if vi < n and w > 0:
                        influences[vi].append((w, bi))
            for v in range(n):
                best = sorted(influences[v], reverse=True)[:4]
                total = sum(w for w, _ in best)
                if not best:                  # no weight: follow the bone the mesh names, if any
                    joints[4 * v], weights[4 * v] = (named[0] if named else static_slot), 1.0
                for k, (w, bi) in enumerate(best):
                    joints[4 * v + k], weights[4 * v + k] = bi, w / total
            for p in pos:
                positions.extend(p[:3])
            for q in nrm or ():
                normals.extend(q[:3])
        else:
            if o.parent_bone in bone_index:
                # bound to one bone: the vertices are in that bone's space; move them to the bind pose so the
                # viewer's skinning (pose x inverse bind) puts them where the bone is
                bound = bone_index[o.parent_bone]
                m = skel["world"][bound]
                for p in pos:
                    positions.extend(_transform_point(m, *p[:3]))
                for q in nrm or ():
                    normals.extend(_transform_dir(m, *q[:3]))
            else:
                for p in pos:
                    positions.extend(p[:3])
                for q in nrm or ():
                    normals.extend(q[:3])
            slot = static_slot if bound is None else bound
            for v in range(n):
                joints[4 * v], weights[4 * v] = slot, 1.0
        lo = [min(positions[i::3]) for i in range(3)]
        hi = [max(positions[i::3]) for i in range(3)]
        idx = ssbh.indices(mesh, o)
        entry = {"name": o.name, "short": short_name(o.name), "subindex": o.subindex, "material": label,
                 "vertices": n, "indices": len(idx), "index_type": "u32" if o.index_u32 else "u16",
                 "sort_bias": o.sort_bias, "depth_write": o.depth_write, "depth_test": o.depth_test,
                 "parent_bone": o.parent_bone, "bounds": [round(x, 4) for x in lo + hi],
                 "position": blob.add(positions.tobytes()), "joints": blob.add(joints.tobytes()),
                 "weights": blob.add(weights.tobytes()),
                 "index": blob.add(array("I" if o.index_u32 else "H", idx).tobytes())}
        if nrm is not None:
            entry["normal"] = blob.add(normals.tobytes())
        if uv0 is not None:
            entry["uv0"] = blob.add(array("f", [c for uv in uv0 for c in uv]).tobytes())
        if uv1 is not None:
            entry["uv1"] = blob.add(array("f", [c for uv in uv1 for c in uv]).tobytes())
        if color is not None:
            entry["color"] = blob.add(bytes(c for rgba in color for c in rgba))
        objects.append(entry)

    used = sorted({t for m in materials.values() for t in m["textures"].values()})
    header = {"format": FORMAT,
              "skeleton": [{"name": b["name"], "parent": b["parent"], "local": [round(x, 7) for x in skel["local"][i]],
                            "world": [round(x, 7) for x in skel["world"][i]],
                            "inv_world": [round(x, 7) for x in skel["inv_world"][i]]}
                           for i, b in enumerate(skel["bones"])],
              "objects": objects, "materials": materials,
              "textures": {t: store.meta[t] for t in used}}
    return header, blob


def model_id(folder):
    """An id for a model and the textures it uses: costumes that share a mesh but not textures get different ids."""
    h = hashlib.sha1()
    for name in ("model.nusktb", "model.numdlb", "model.numatb", "model.numshb"):
        h.update(repr(folder.where(name)).encode())
    names = set()
    for m in ssbh.read_materials(folder.get("model.numatb")):
        for pid, v in m["params"].items():
            if ssbh.TEXTURE0 <= pid < ssbh.TEXTURE0 + 16 and isinstance(v, str) and v and not v.startswith("#"):
                names.add(v)
    for n in sorted(names):
        if n.startswith("/"):
            index = folder.arc.path_index(n[1:].lower() + ".nutexb")
            where = folder.arc.where(index)[:2] if index is not None else None
        else:
            where = folder.where(n.lower() + ".nutexb")
        h.update(("%s=%r;" % (n, where)).encode())
    return h.hexdigest()[:16]


# ------------------------------------------------------------------ animations
KEPT_MATERIAL_TRACKS = {"CustomVector0", "CustomVector3", "CustomVector6", "CustomVector8", "CustomVector13",
                        "CustomVector31", "nfTexture0[0]", "nfTexture1[0]"}


def _runs(values, frames):
    out = []
    for f in range(frames):
        v = values[min(f, len(values) - 1)]
        if out and out[-1][2] == v:
            out[-1][1] += 1
        else:
            out.append([f, 1, v])
    return out


def build_animation(data):
    """(header, blob) of one animation file."""
    a = ssbh.read_animation(data)
    frames = max(1, a["frames"])
    blob = container.Blob()
    bones, visibility, materials, skipped = [], [], [], 0
    frame_parts = []                         # per animated bone: (bytes of its frames, whether it is the root "Trans")
    for gtype, nodes in a["groups"]:
        for name, tracks in nodes:
            for t in tracks:
                try:
                    values = anim.decode(t)
                except (anim.TrackError, struct.error, ValueError):
                    skipped += 1
                    continue
                if not values:
                    continue
                if gtype == ssbh.GROUP_TRANSFORM:
                    compensate = int(values[0][3])
                    flat = [tuple(v[0]) + tuple(v[1]) + tuple(v[2]) for v in values]
                    if all(v == flat[0] for v in flat):
                        bones.append({"name": name, "compensate": compensate,
                                      "const": [round(x, 7) for x in flat[0]]})
                    else:
                        arr = array("f")
                        for f in range(frames):
                            arr.extend(flat[min(f, len(flat) - 1)])
                        raw = arr.tobytes()
                        bones.append({"name": name, "compensate": compensate, "data": blob.add(raw)})
                        frame_parts.append((raw, name == "Trans"))
                elif gtype == ssbh.GROUP_VISIBILITY:
                    visibility.append({"name": name, "runs": [[s, n, bool(v)] for s, n, v in _runs(values, frames)]})
                elif gtype == ssbh.GROUP_MATERIAL and t.name in KEPT_MATERIAL_TRACKS:
                    rounded = [[round(x, 5) for x in (v if isinstance(v, tuple) else (v,))] for v in values]
                    materials.append({"material": name, "param": t.name,
                                      "runs": [[s, n, list(v)] for s, n, v in
                                               _runs([tuple(r) for r in rounded], frames)]})
    # frames that look the same (the pose without the root's travel, visibility, material values) form segments
    vis_rows = [tuple(_value_at(v["runs"], f) for v in visibility) for f in range(frames)]
    mat_rows = [tuple(tuple(_value_at(m["runs"], f)) for m in materials) for f in range(frames)]
    keys, pose_keys = [], []
    for f in range(frames):
        parts = []
        for raw, is_root in frame_parts:
            chunk = raw[f * 40:(f + 1) * 40]
            parts.append(chunk[:28] if is_root else chunk)          # (Trans: scale and rotation, not its travel)
        pose = b"".join(parts)
        keys.append((pose, vis_rows[f], mat_rows[f]))
        pose_keys.append(pose)
    same = sum(1 for f in range(1, frames) if keys[f] == keys[f - 1])
    stepped = frames > 2 and same * 2 >= frames - 1
    seen, segments = {}, []
    for f in range(frames):
        k = keys[f] if stepped else (vis_rows[f], mat_rows[f])
        sid = seen.setdefault(k, len(seen))
        if segments and segments[-1][2] == sid:
            segments[-1][1] += 1
        else:
            segments.append([f, 1, sid])
    header = {"format": FORMAT, "name": a["name"], "frames": frames, "bones": bones, "visibility": visibility,
              "materials": materials, "stepped": stepped, "segments": segments, "distinct": len(seen)}
    if skipped:
        header["skipped_tracks"] = skipped
    return header, blob


def _value_at(runs, f):
    for s, n, v in runs:
        if s <= f < s + n:
            return v
    return runs[-1][2]


# ------------------------------------------------------------------ the fighter
class Context:
    """Per-process state of a conversion (an Arc of its own in each worker)."""
    arc = None


def _init_worker(source):
    from .arc import Arc
    from .sources import open_source
    Context.arc = Arc(open_source(source))


def _animation_job(job):
    index, out_path = job
    data = Context.arc.read_index(index)
    header, blob = build_animation(data)
    container.write(out_path, b"UDVA", header, blob)
    return {"frames": header["frames"], "stepped": header["stepped"], "distinct": header["distinct"],
            "visibility": sorted({v["name"] for v in header["visibility"]})}


def _model_job(job):
    out, refs_by_kind = job
    arc = Context.arc
    store = TextureStore(arc, out)
    results = {}
    for key, (refs, fallback_refs) in refs_by_kind.items():
        fallback = Folder(arc, fallback_refs) if fallback_refs else None
        folder = Folder(arc, refs, fallback)
        mid = model_id(folder)
        path = os.path.join(out, "models", mid + ".udvm")
        if not os.path.exists(path):
            header, blob = build_model(folder, store)
            container.write(path, b"UDVM", header, blob)
        results[key] = "models/%s.udvm" % mid
    return results


def _bones_of_model(folder):
    try:
        return {b["name"] for b in ssbh.read_skeleton(folder.get("model.nusktb"))["bones"]}
    except Exception:
        return set()


def _animated_bones(arc, refs, sample=6):
    names = set()
    for r in [r for r in refs if r.name != hash40("motion_list.bin")][:sample]:
        data = arc.read_index(r.index)
        if data[:4] != b"HBSS":
            continue
        for gtype, nodes in ssbh.read_animation(data)["groups"]:
            if gtype == ssbh.GROUP_TRANSFORM:
                names.update(n for n, _ in nodes)
    return names


def discover(arc, fighter, costume_list):
    """The fighter's models and animation folders: {"models": {kind: {costume: (refs, fallback refs)}},
    "motions": {kind: refs}, "labels": {kind: label}}."""
    has_mesh, has_list = hash40("model.numshb"), hash40("motion_list.bin")
    groups = {c: by_parent(arc.group("fighter/%s/%s" % (fighter, c))) for c in costume_list}
    c00 = groups[costume_list[0]]
    first = costume_list[0]
    model_dirs = [p for p, refs in c00.items() if any(r.name == has_mesh for r in refs)]
    motion_dirs = [p for p, refs in c00.items() if any(r.name == has_list for r in refs)]
    body_model = hash40("fighter/%s/model/body/%s/" % (fighter, first))
    body_motion = hash40("fighter/%s/motion/body/c00/" % fighter)
    names = {body_model: "body", body_motion: "body"}
    for word in ARTICLE_WORDS:
        for kind in ("model", "motion"):
            names[hash40("fighter/%s/%s/%s/%s/" % (fighter, kind, word, first if kind == "model" else "c00"))] = word
    kinds, counter = {}, 0
    for p in sorted(model_dirs, key=lambda p: (p != body_model, names.get(p, "~"), p)):
        if p in names:
            kinds[p] = names[p]
        else:
            counter += 1
            kinds[p] = "prop%d" % counter
    # animation folders: named ones by name, the others by the bones they move
    motions = {}
    bones = {p: _bones_of_model(Folder(arc, c00[p])) for p in model_dirs}
    for p in motion_dirs:
        if p in names and names[p] in kinds.values():
            motions[names[p]] = c00[p]
            continue
        moved = _animated_bones(arc, c00[p])
        if not moved:
            continue
        best = max(model_dirs, key=lambda m: len(moved & bones[m]) / len(moved))
        if len(moved & bones[best]) / len(moved) >= 0.6 and kinds[best] not in motions:
            motions[kinds[best]] = c00[p]
    # each model in every costume: the folder holding the same file names, falling back on the first costume's
    models = defaultdict(dict)
    for p in model_dirs:
        names_here = {r.name for r in c00[p]}
        for c in costume_list:
            g = groups[c]
            if c == first:
                models[kinds[p]][c] = (c00[p], None)
                continue
            target = hash40("fighter/%s/model/body/%s/" % (fighter, c)) if kinds[p] == "body" else None
            if target is None and kinds[p] in ARTICLE_WORDS:
                target = hash40("fighter/%s/model/%s/%s/" % (fighter, kinds[p], c))
            if target not in g:
                cands = [q for q, refs in g.items() if any(r.name == has_mesh for r in refs)]
                scored = [(len(names_here & {r.name for r in g[q]}) / len(names_here | {r.name for r in g[q]}), q)
                          for q in cands]
                scored = [s for s in scored if s[0] >= 0.6]
                target = max(scored)[1] if scored else None
            if target is not None and target in g:
                models[kinds[p]][c] = (g[target], c00[p])
    return {"models": dict(models), "motions": motions}


def convert_fighter(cfg, fighter, costume_list=None, articles=True, jobs=None, log=print):
    from .arc import Arc
    from .sources import open_source
    from .__main__ import costumes as all_costumes
    arc = Arc(open_source(cfg["source"]))
    out = os.path.join(cfg["output"], fighter)
    available = all_costumes(arc, fighter)
    if not available:
        raise SystemExit("udv: no fighter %r in this data.arc (see `udv fighters`)" % fighter)
    costume_list = [c for c in (costume_list or available) if c in available]
    found = discover(arc, fighter, costume_list)
    if not articles:
        found["models"] = {"body": found["models"]["body"]}
        found["motions"] = {k: v for k, v in found["motions"].items() if k == "body"}
    log("%s (%s): %d costume(s), models: %s" % (fighter, fighters.display(fighter), len(costume_list),
                                                ", ".join(found["models"])))
    with Pool(jobs or min(16, os.cpu_count() or 4), initializer=_init_worker, initargs=(cfg["source"],)) as pool:
        # models, one job per costume
        model_jobs = []
        for c in costume_list:
            refs_by_kind = {}
            for kind, per_costume in found["models"].items():
                if c in per_costume:
                    refs, fallback = per_costume[c]
                    refs_by_kind[kind] = (refs, fallback)
            model_jobs.append((out, refs_by_kind))
        model_files = defaultdict(dict)
        for c, result in zip(costume_list, pool.map(_model_job, model_jobs)):
            for kind, path in result.items():
                model_files[kind][c] = path
        log("  models and textures written")
        # animations
        anim_jobs, anim_meta = [], []
        for kind, refs in found["motions"].items():
            info = _motion_info(arc, refs)
            for r in refs:
                if r.name == hash40("motion_list.bin"):
                    continue
                data_name = _anim_name(arc, r)
                if data_name is None:
                    continue
                stem = data_name[:-len(".nuanmb")]
                rel = "anims/%s/%s.udva" % (kind, stem)
                anim_jobs.append((r.index, os.path.join(out, rel)))
                anim_meta.append((kind, stem, rel, info.get(r.name, {})))
        results = pool.map(_animation_job, anim_jobs, chunksize=8)
    animations = defaultdict(list)
    for (kind, stem, rel, info), res in zip(anim_meta, results):
        animations[kind].append({"name": stem, "file": rel, "frames": res["frames"], "title": labels.title(stem),
                                 "group": labels.group(stem), "stepped": res["stepped"], "distinct": res["distinct"],
                                 **info})
    # props that play an animation of the same name alongside the body's
    by_kind = {k: {a["name"] for a in v} for k, v in animations.items()}
    for a in animations.get("body", []):
        # (the same name, or without the body's own facing suffix: "j01appeallwr" plays the prop's "j01appeallw")
        alt = a["name"][:-1] if a["name"][-1:] in ("l", "r") else None
        with_props = [k for k in animations if k != "body" and (a["name"] in by_kind[k] or alt in by_kind[k])]
        if with_props:
            a["props"] = with_props
    for v in animations.values():
        v.sort(key=lambda a: a["name"])
    visibility = {k: default_visibility(out, model_files[k], animations.get(k, []))
                  for k in model_files}
    doc = {"format": FORMAT, "name": fighter, "display": fighters.display(fighter), "game_version": arc.version_text,
           "costumes": costume_list, "models": {k: model_files[k] for k in found["models"] if k in model_files},
           "visibility": visibility, "animations": animations}
    with open(os.path.join(out, "fighter.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    _update_index(cfg["output"], doc)
    log("  %d animations (%s)" % (sum(len(v) for v in animations.values()),
                                  ", ".join("%s %d" % (k, len(v)) for k, v in animations.items())))
    return doc


def default_visibility(out, model_paths, animations):
    """{mesh: shown} where an animation without a track for the mesh should not show it as visible.

    The game keeps each fighter's starting visibility in the animation a00defaulteyelid (visibility tracks only:
    the default face, eyes and held items); a mesh it does not cover is shown (some fighters' whole body is such a
    mesh). A level-of-detail mesh ("..._low" beside "..._high") is hidden."""
    shorts = set()
    for path in set(model_paths.values()):
        _magic, header = container.read_header(os.path.join(out, path))
        shorts.update(o["short"] for o in header["objects"])
    out_map = {}
    default = next((a for a in animations if a["name"].endswith("defaulteyelid")), None)
    if default:
        _magic, header = container.read_header(os.path.join(out, default["file"]))
        out_map.update({v["name"]: bool(v["runs"][0][2]) for v in header["visibility"]})
    for s in sorted(shorts):
        if s not in out_map and s.endswith(("_low", "_mid")) and s.rsplit("_", 1)[0] + "_high" in shorts:
            out_map[s] = False
    return out_map


def _anim_name(arc, ref):
    data = arc.read_index(ref.index)
    name = animation_file_name(data)
    if name and hash40(name) == ref.name:
        return name
    return "%s.nuanmb" % hex40(ref.name) if data[:4] == b"HBSS" else None


def _motion_info(arc, refs):
    """{animation file name hash: {"loop", "move", "cancel_frame", "blend"}} from the folder's motion list."""
    lst = [r for r in refs if r.name == hash40("motion_list.bin")]
    if not lst:
        return {}
    try:
        rows = motionlist.read(arc.read_index(lst[0].index))
    except (motionlist.MotionListError, struct.error):
        return {}
    info = {}
    for row in rows:
        for h in row["animations"]:
            d = info.setdefault(h & 0xFFFFFFFFFF, {"loop": False, "move": False, "cancel_frame": 0, "blend": 0})
            d["loop"] |= bool(row["flags"] & motionlist.LOOP)
            d["move"] |= bool(row["flags"] & motionlist.MOVE)
            d["cancel_frame"] = max(d["cancel_frame"], row["cancel_frame"])
            d["blend"] = max(d["blend"], row["blend"])
    return info


def _update_index(output, doc):
    path = os.path.join(output, "index.json")
    index = {"format": FORMAT, "fighters": []}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            index = json.load(f)
    entries = [e for e in index.get("fighters", []) if e["name"] != doc["name"]]
    entries.append({"name": doc["name"], "display": doc["display"], "costumes": doc["costumes"]})
    entries.sort(key=lambda e: e["display"].lower())
    index["fighters"] = entries
    index["game_version"] = doc["game_version"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=1, ensure_ascii=False)
