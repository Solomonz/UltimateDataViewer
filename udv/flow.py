"""FLOW.md: every animation of a converted fighter as pseudocode: which picture (pose and meshes) is shown, for how
many frames, in order. Stepped animations (one pose held for several frames, then swapped) read as a short list
of held pictures; smooth ones as runs of frames with the same meshes shown."""
import os

from .converted import Anim, combined_segments, load_fighter


def _shown(anim, frame, defaults):
    vis = anim.visible_at(frame)
    return sorted(s for s in set(vis) | set(defaults) if vis.get(s, defaults.get(s, True)))


def flow_block(anim, meta, defaults, props=()):
    secs = anim.frames / 60
    stepped = anim.stepped and all(p.stepped for p in props)
    segments = combined_segments([anim, *props]) if stepped else anim.segments
    distinct = len({s[2] for s in segments})
    kind = ("stepped: %d distinct picture%s, each held" % (distinct, "" if distinct == 1 else "s")
            if stepped else "smooth: the pose changes every frame")
    notes = ["%d frames (%.2f s)" % (anim.frames, secs), kind]
    if meta.get("loop"):
        notes.append("loops")
    if meta.get("cancel_frame"):
        notes.append("can be cut short from frame %d" % meta["cancel_frame"])
    if meta.get("props"):
        notes.append("with props: %s" % ", ".join(meta["props"]))
    lines = ["### %s" % meta["title"], "", "`%s` · %s" % (meta["name"], " · ".join(notes)), "", "```",
             "animation %s:" % meta["name"]]
    previous = None
    for start, length, sprite in segments:
        shown = _shown(anim, start, defaults)
        if previous is None:
            what = ", ".join(shown) or "nothing"
        else:
            what = " ".join(["+" + s for s in shown if s not in previous] +
                            ["-" + s for s in previous if s not in shown]) or "same meshes"
        previous = shown
        span = "frame %d" % (start + 1) if length == 1 else "frames %d-%d" % (start + 1, start + length)
        head = "show %02d" % sprite if stepped else "pose moves"
        lines.append("    %s  hold %3d   # %s   [%s]" % (head, length, span, what))
    lines += ["    " + ("repeat" if meta.get("loop") else "end"), "```", ""]
    return lines


def write_flow(cfg, fighter, kind="body"):
    doc = load_fighter(cfg["output"], fighter)
    out = os.path.join(cfg["output"], fighter)
    defaults = doc.get("visibility", {}).get(kind, {})
    metas = doc["animations"].get(kind, [])
    lines = ["# %s: the flow of every animation" % doc["display"], "",
             "Made by `udv flow` from the game's animation files (game version %s). Each block is one animation "
             "file. `show NN` is a picture (the same number is the same picture: the pose and the meshes shown); "
             "`hold` is for how many frames (60 per second); in brackets, the meshes shown, then what changes." %
             doc["game_version"], "",
             "Titles are a reading of the file names; the file names are the game's.", ""]
    group = None
    for meta in metas:
        if meta["group"] != group:
            group = meta["group"]
            lines += ["## " + group, ""]
        props = []
        for k in meta.get("props", []) if kind == "body" else []:
            names = {a["name"]: a["file"] for a in doc["animations"].get(k, [])}
            file = names.get(meta["name"]) or names.get(meta["name"][:-1])
            if file:
                props.append(Anim(os.path.join(out, file)))
        lines += flow_block(Anim(os.path.join(out, meta["file"])), meta, defaults, props)
    path = os.path.join(out, "FLOW.md" if kind == "body" else "FLOW-%s.md" % kind)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("%s: %d animations -> %s" % (fighter, len(metas), path))
