# SPDX-License-Identifier: GPL-3.0-or-later
"""Flat sprites drawn in Python: every mesh in one colour per material, seen from the side, with no lighting. This
is how the game draws Mr. Game & Watch (flat shapes with outlines, one layer per subindex: outer outline, inner
outline, body), so his sprites come out as the game shows them; other fighters come out as flat silhouettes.

Works from converted data (`udv convert` first) and needs Pillow (pip install pillow).

    output/<fighter>/flat/<costume>/animations/<name>/NN.png   each distinct picture, on one canvas per animation
                                    animations/<name>/<name>.apng and .gif, timeline.json
                                    props/<prop>/<name>/...    a prop's animations that no body animation plays
                                    meshes/<model>/<mesh>.png  every mesh alone, in the rest pose
                                    meshes.png                 all of them on one labelled sheet

The rules the viewer follows apply here too: each costume's own animations and default visibility; the front view
for what the game shows from the front (results screens); for meshes the game picks one of in code (Mr. Game &
Watch's Judge numbers), the first is drawn, and NN_<mesh>.png has each; a canvas is kept under 4096 pixels by
drawing it smaller (timeline.json gives the scale used).
"""
import json
import os
from multiprocessing import Pool

from . import texture
from .converted import Anim, Container, Model, combined_segments, load_fighter, skinned_positions

PASSES = {"opaque": 0, "far": 1, "sort": 2, "near": 3}
MAX_SIDE = 4096


def _pillow():
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise SystemExit("udv flat needs Pillow: pip install pillow (or uv sync --extra flat)")
    return Image, ImageDraw


def material_colors(out, model):
    """{material label: (r, g, b)}: the average colour of each material's colour texture, else its emission
    texture (as the viewer's 2-D mode does)."""
    colors = {}
    for label, m in model.materials.items():
        tid = m["textures"].get("Texture0") or m["textures"].get("Texture5")   # (colour, else emission)
        if not tid:
            if not m.get("shader"):                     # a mesh the files give no material: plain grey
                colors[label] = (140, 140, 140)
            continue
        c = Container(os.path.join(out, "textures", tid + ".udvt"))
        info, ref = c.header, c.header["data"]
        try:
            img = texture.to_pillow(info, bytes(c.data[ref[0]:ref[0] + ref[1]]))
        except texture.TextureError:
            continue
        small = img.resize((16, 16))
        px = [p for p in small.getdata() if p[3] > 0]
        if px:
            colors[label] = tuple(round(sum(p[i] for p in px) / len(px)) for i in range(3))
    return colors


def _pass(model, o):
    shader = model.materials[o["material"]].get("shader") or ""
    return PASSES.get(shader.rsplit("_", 1)[-1], 0)


def parts(items, frame, view="side", hidden=()):
    """[(sort key, colour, [(x, y) per vertex], indices)] of what shows at a frame, in drawing order. Side view
    (the game's): x is the fighter's forward axis (z); front view: x is his left (x). y is up. `hidden`: meshes of
    the first item not to draw."""
    out = []
    across = 2 if view == "side" else 0
    for n, (model, anim, defaults, colors) in enumerate(items):
        rows = model.skin(anim, frame)
        vis = anim.visible_at(frame) if anim else {}
        for k, o in enumerate(model.objects):
            if not vis.get(o["short"], defaults.get(o["short"], True)) or (n == 0 and o["short"] in hidden):
                continue
            blend = model.materials[o["material"]].get("blend") or {}
            if blend.get("src") == 0 and blend.get("dst") == 1:
                continue
            color = colors.get(o["material"])
            if color is None:
                continue
            pts = [(p[across], p[1]) for p in skinned_positions(model, o, rows)]
            out.append(((o["subindex"], _pass(model, o), o["sort_bias"], n, k), color, pts, model.arrays(o)[3]))
    out.sort(key=lambda p: p[0])
    return out


def bounds(ps):
    xs = [x for _, _, pts, _ in ps for x, _ in pts]
    ys = [y for _, _, pts, _ in ps for _, y in pts]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def draw(ps, box, scale, ss=4):
    Image, ImageDraw = _pillow()
    x0, y0, x1, y1 = box
    w, h = max(1, round((x1 - x0) * scale)), max(1, round((y1 - y0) * scale))
    k = scale * ss
    img = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for _, color, pts, idx in ps:
        s = [((x - x0) * k, (y1 - y) * k) for x, y in pts]
        fill = tuple(color) + (255,)
        for i in range(0, len(idx) - 2, 3):
            d.polygon((s[idx[i]], s[idx[i + 1]], s[idx[i + 2]]), fill=fill)
    return img.resize((w, h), Image.LANCZOS)


def _gif_frame(img, matte):
    Image, _ = _pillow()
    bg = Image.new("RGBA", img.size, tuple(matte) + (255,))
    bg.alpha_composite(img)
    p = bg.convert("RGB").quantize(colors=64, dither=Image.Dither.NONE)
    pal = p.getpalette()[:64 * 3]
    p.putpalette(pal + [0] * (768 - len(pal)))
    p.paste(255, mask=img.getchannel("A").point(lambda a: 255 if a < 128 else 0))
    return p


# ------------------------------------------------------------------ batch, one worker per animation
class Job:
    items = None


def _init(out, model_paths, defaults, prop_anims, choices):
    Job.out, Job.defaults, Job.prop_anims, Job.choices = out, defaults, prop_anims, choices
    Job.models = {k: Model(os.path.join(out, p)) for k, p in model_paths.items()}
    Job.colors = {k: material_colors(out, m) for k, m in Job.models.items()}


def _animation(task):
    meta, kind, file, scale, dest = task
    anim = Anim(os.path.join(Job.out, file))
    items = [(Job.models[kind], anim, Job.defaults.get(kind, {}), Job.colors[kind])]
    anims = [anim]
    for prop in meta.get("props", []) if kind == "body" else []:
        pfile = Job.prop_anims.get((prop, meta["name"])) or Job.prop_anims.get((prop, meta["name"][:-1]))
        if pfile and prop in Job.models:
            a = Anim(os.path.join(Job.out, pfile))
            items.append((Job.models[prop], a, Job.defaults.get(prop, {}), Job.colors[prop]))
            anims.append(a)
    view = meta.get("camera") or "side"
    groups = [g for g in Job.choices.get(kind, []) if g["name"] in meta.get("choices", [])]
    hidden = {m for g in groups for m in g["members"][1:]}          # the first of each group is drawn
    stepped = all(a.stepped for a in anims)
    segs = combined_segments(anims) if stepped else [[f, 1, f] for f in range(anim.frames)]
    firsts = {}
    for start, _, sid in segs:
        firsts.setdefault(sid, start)
    pictures = {sid: parts(items, f, view, hidden) for sid, f in firsts.items()}
    every = [m for g in groups for m in g["members"]]
    boxes = [b for b in (bounds(p) for p in pictures.values()) if b]
    for sid, f in firsts.items():                       # (the canvas fits every variant)
        if every:
            b = bounds(parts(items, f, view, ()))
            if b:
                boxes.append(b)
    if not boxes:
        return meta["name"], 0
    box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    scale = min(scale, (MAX_SIDE - 8) / max(box[2] - box[0], box[3] - box[1], 1e-6))
    pad = 3 / scale
    box = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
    os.makedirs(dest, exist_ok=True)
    order = list(firsts)
    images = {}
    for i, sid in enumerate(order):
        images[sid] = draw(pictures[sid], box, scale)
        images[sid].save(os.path.join(dest, "%02d.png" % i), optimize=True)
        for g in groups:
            for member in g["members"]:
                others = {m for m in every if m != member}
                draw(parts(items, firsts[sid], view, others), box, scale).save(
                    os.path.join(dest, "%02d_%s.png" % (i, member)), optimize=True)
    runs = [{"sprite": order.index(sid), "start": start, "frames": n} for start, n, sid in segs]
    seq = [images[order[r["sprite"]]] for r in runs]
    seq[0].save(os.path.join(dest, meta["name"] + ".apng"), format="PNG", save_all=True, append_images=seq[1:],
                duration=[r["frames"] * 1000 / 60 for r in runs], loop=0, disposal=1, blend=0)
    colors = Job.colors[kind]
    matte = max(colors.values(), key=sum) if colors else (128, 128, 128)
    gifs = {sid: _gif_frame(images[sid], matte) for sid in order}
    t, durations = 0.0, []
    for r in runs:                         # GIF counts in 1/100 s: carry the rounding along, 20 ms at least
        t += r["frames"] * 1000 / 60
        durations.append(max(20, int(round((t - sum(durations)) / 10)) * 10))
    gseq = [gifs[order[r["sprite"]]] for r in runs]
    gseq[0].save(os.path.join(dest, meta["name"] + ".gif"), save_all=True, append_images=gseq[1:],
                 duration=durations, loop=0, transparency=255, disposal=2, optimize=False)
    timeline = {"animation": meta["name"], "fps": 60, "frames": anim.frames, "view": view,
                "pixels_per_unit": round(scale, 4), "size": list(images[order[0]].size),
                "origin": [round(-box[0] * scale, 2), round(box[3] * scale, 2)],
                "sprites": ["%02d.png" % i for i in range(len(order))], "timeline": runs}
    if groups:
        timeline["variants"] = {g["name"]: ["%02d_%s.png" % (i, m) for i in range(len(order)) for m in g["members"]]
                                for g in groups}
    with open(os.path.join(dest, "timeline.json"), "w", encoding="utf-8") as f:
        json.dump(timeline, f, indent=1)
    return meta["name"], len(order)


def _meshes(out, models, defaults, colors, scale, dest):
    Image, ImageDraw = _pillow()
    tiles = []
    for kind, model in models.items():
        for short in sorted({o["short"] for o in model.objects}, key=lambda s: [o["short"] for o in model.objects].index(s)):
            only = {s: s == short for s in {o["short"] for o in model.objects}}
            ps = parts([(model, None, only, colors[kind])], 0)
            box = bounds(ps)
            if not box:
                continue
            pad = 2 / scale
            img = draw(ps, (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad), scale)
            folder = os.path.join(dest, "meshes", kind)
            os.makedirs(folder, exist_ok=True)
            img.save(os.path.join(folder, short + ".png"), optimize=True)
            tiles.append(("%s/%s" % (kind, short), img))
    if tiles:
        cell, cols = 180, 12
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGBA", (cols * cell, rows * (cell + 14)), (214, 222, 205, 255))
        d = ImageDraw.Draw(sheet)
        for i, (name, img) in enumerate(tiles):
            th = img.copy()
            th.thumbnail((cell - 12, cell - 12))
            x, y = (i % cols) * cell, (i // cols) * (cell + 14)
            sheet.alpha_composite(th, (x + (cell - th.width) // 2, y + (cell - th.height) // 2))
            d.text((x + 3, y + cell), name, fill=(0, 0, 0, 255))
        sheet.save(os.path.join(dest, "meshes.png"))
    return len(tiles)


def flat_fighter(cfg, fighter, costume_list=None, scale=24, only=None, jobs=None):
    _pillow()
    doc = load_fighter(cfg["output"], fighter)
    out = os.path.join(cfg["output"], fighter)
    first = doc["costumes"][0]
    for costume in costume_list or [first]:
        if costume not in doc["costumes"]:
            print("%s: no costume %s (it has %s)" % (fighter, costume, ", ".join(doc["costumes"])))
            continue

        def here(metas):
            """The animations this costume has, each with this costume's file."""
            return [(m, m.get("files", {}).get(costume, m["file"])) for m in metas
                    if (not m.get("costumes") or costume in m["costumes"]) and (not only or m["name"] in only)]
        paths = {k: per.get(costume) or per[first] for k, per in doc["models"].items()}
        defaults = dict(doc.get("visibility", {}))
        defaults.update(doc.get("costume_visibility", {}).get(costume, {}))
        dest = os.path.join(out, "flat", costume)
        models = {k: Model(os.path.join(out, p)) for k, p in paths.items()}
        colors = {k: material_colors(out, m) for k, m in models.items()}
        n_meshes = _meshes(out, models, defaults, colors, max(scale, 40), dest)
        prop_anims = {(k, m["name"]): f for k, v in doc["animations"].items() if k != "body" for m, f in here(v)}
        tasks = [(m, "body", f, scale, os.path.join(dest, "animations", m["name"]))
                 for m, f in here(doc["animations"].get("body", []))]
        # a prop's animations that no body animation plays with it: drawn alone
        played = {(k, n) for m in doc["animations"].get("body", []) for k in m.get("props", [])
                  for n in (m["name"], m["name"][:-1])}
        for kind, metas in doc["animations"].items():
            if kind == "body" or kind not in paths:
                continue
            tasks += [(m, kind, f, scale, os.path.join(dest, "props", kind, m["name"])) for m, f in here(metas)
                      if (kind, m["name"]) not in played]
        with Pool(jobs or min(16, os.cpu_count() or 4), initializer=_init,
                  initargs=(out, paths, defaults, prop_anims, doc.get("choices", {}))) as pool:
            done = pool.map(_animation, tasks, chunksize=2)
        print("%s %s: %d meshes, %d animations, %d pictures -> %s" % (
            fighter, costume, n_meshes, len(done), sum(n for _, n in done), dest))
