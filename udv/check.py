# SPDX-License-Identifier: GPL-3.0-or-later
"""udv check: read back everything `udv convert` wrote for some fighters and report what the viewer could not show.

For every costume and model: the model file and the textures it names. For every animation the costume plays: its
file, its frames, and whether the costume's skeleton has any of the bones it moves (an animation made for another
skeleton leaves the model standing still).
"""
import os

from . import container
from .converted import load_fighter


def check_fighter(cfg, fighter):
    """[problem] for one converted fighter."""
    doc = load_fighter(cfg["output"], fighter)
    out = os.path.join(cfg["output"], fighter)
    problems, notes = [], []
    counts = {"models": 0, "animations": 0}
    skeletons = {}
    for kind, per in doc["models"].items():
        for costume, path in per.items():
            full = os.path.join(out, path)
            if not os.path.exists(full):
                problems.append("%s %s: model file %s is missing" % (kind, costume, path))
                continue
            if path not in skeletons:
                _m, h = container.read_header(full)
                skeletons[path] = {b["name"] for b in h["skeleton"]}
                for tid in h["textures"]:
                    if not os.path.exists(os.path.join(out, "textures", tid + ".udvt")):
                        problems.append("%s %s: texture %s is missing" % (kind, costume, tid))
                if not h["objects"]:
                    problems.append("%s %s: the model has no meshes" % (kind, costume))
            counts["models"] += 1
    counts["sounds"] = 0
    for bank, entries in (doc.get("sounds") or {}).get("banks", {}).items():
        for e in entries:
            if not os.path.exists(os.path.join(out, e["file"])):
                problems.append("sound %s (%s) is missing: %s" % (e["name"], bank, e["file"]))
            counts["sounds"] += 1
    seen = {}
    for kind, metas in doc["animations"].items():
        per = doc["models"].get(kind)
        if not per:
            problems.append("%s: animations but no model" % kind)
            continue
        for costume in doc["costumes"]:
            model = per.get(costume) or per.get(doc["costumes"][0])
            for m in metas:
                if m.get("costumes") and costume not in m["costumes"]:
                    continue
                file = m.get("files", {}).get(costume, m["file"])
                key = (file, model)
                if key in seen:
                    continue
                full = os.path.join(out, file)
                if not os.path.exists(full):
                    problems.append("%s %s %s: file %s is missing" % (kind, costume, m["name"], file))
                    seen[key] = True
                    continue
                _m, h = container.read_header(full)
                moved = [b["name"] for b in h["bones"]]
                if h["frames"] < 1:
                    problems.append("%s %s %s: no frames" % (kind, costume, m["name"]))
                if moved and skeletons.get(model) is not None:
                    # (some animations also carry another skeleton's bones: being thrown moves the thrower's too;
                    # only one that moves none of this model's bones shows nothing)
                    if not any(b in skeletons[model] for b in moved):
                        notes.append("%s %s %s: moves %d bones, none of them this model's"
                                        % (kind, costume, m["name"], len(moved)))
                seen[key] = True
                counts["animations"] += 1
    return counts, problems, notes


def check(cfg, names):
    """Prints a line per fighter; returns how many problems (missing or unreadable files) were found. Notes (what
    the game data itself has that shows nothing) are listed but are not problems."""
    total_problems = 0
    for name in names:
        counts, problems, notes = check_fighter(cfg, name)
        total_problems += len(problems)
        status = "ok" if not problems else "%d problem(s)" % len(problems)
        if notes:
            status += ", %d note(s)" % len(notes)
        print("%-12s %3d models, %5d animation/model pairs, %4d sounds: %s" % (
            name, counts["models"], counts["animations"], counts["sounds"], status))
        for p in problems[:20]:
            print("    problem: " + p)
        if len(problems) > 20:
            print("    ... and %d more" % (len(problems) - 20))
        for n in notes[:8]:
            print("    note: " + n)
        if len(notes) > 8:
            print("    ... and %d more notes" % (len(notes) - 8))
    return total_problems
