# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy a fighter's files out of data.arc as they are, grouped by folder, with the names that can be recovered."""
import os
from collections import defaultdict

from .hashing import hash40, hex40
from .naming import name_of


def folder_names(fighter, costume):
    """{folder hash: name} for the folders whose names are known."""
    names = {}
    for kind in ("model", "motion"):
        names[hash40("fighter/%s/%s/body/%s/" % (fighter, kind, costume))] = "%s/body" % kind
    return names


def extract_fighter(arc, fighter, costume_list, out, extra_names=None):
    for costume in costume_list:
        refs = arc.group("fighter/%s/%s" % (fighter, costume))
        if not refs:
            print("%s: no files for %s" % (fighter, costume))
            continue
        folders = folder_names(fighter, costume)
        by_folder = defaultdict(list)
        for ref in refs:
            by_folder[ref.parent].append(ref)
        written = 0
        for parent, files in sorted(by_folder.items(), key=lambda kv: folders.get(kv[0], "~" + hex40(kv[0]))):
            folder = os.path.join(out, costume, folders.get(parent, "folder-" + hex40(parent)))
            os.makedirs(folder, exist_ok=True)
            for ref in files:
                data = arc.read_index(ref.index)
                with open(os.path.join(folder, name_of(ref, data, extra_names)), "wb") as f:
                    f.write(data)
                written += 1
        print("%s %s: %d files in %d folders -> %s" % (fighter, costume, written, len(by_folder),
                                                      os.path.join(out, costume)))
