#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run before pushing this repository anywhere public: every file git tracks and every object in its history is
checked, and nothing is published if anything is found.

    python3 tools/publish_check.py

It looks for:
  - this computer's home folder, user name and host name, and the git email outside commits' author lines;
  - files that are the game's data or made from it: files starting as the game's formats (data.arc, model,
    animation, texture and sound files) or as this tool's converted files, WAV/PNG/APNG/GIF/zip files, anything
    under output/, and config.json;
  - long hex strings, the form console keys take;
  - files over 1 MB;
  - commit times that are not in UTC (a commit records the committer's time zone).
"""
import os
import re
import socket
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME_MAGICS = (b"\x10\x32\x54\x76\x98\xef\xcd\xab", b"HBSS", b"NUS3", b"IDSP", b"BNTX", b"SSBUROM1", b"UDVM",
               b"UDVA", b"UDVT", b"RIFF", b"\x89PNG", b"GIF8", b"PK\x03\x04", b"MSBT", b"FLYT")
HEX_KEY = re.compile(rb"\b[0-9a-fA-F]{32,}\b")
BIG = 1 << 20


def git(*args, data=None):
    return subprocess.run(["git", "-C", ROOT, *args], input=data, capture_output=True, check=True).stdout


def identifiers():
    """{label: regex} for what would identify this computer: its home folder, and its user and host names as whole
    words (a short name is part of many ordinary words)."""
    user = ""
    try:
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError):
        user = os.environ.get("USERNAME", "")
    out = {"home folder": re.compile(re.escape(os.path.expanduser("~").encode()))}
    for label, name in (("user name", user), ("host name", socket.gethostname())):
        if name and len(name) >= 2:
            out[label] = re.compile(rb"(?<![A-Za-z0-9_.-])" + re.escape(name.encode()) + rb"(?![A-Za-z0-9_-])")
    return out


def objects():
    """(type, size, bytes) of every object in the history."""
    ids = [line.split()[0] for line in git("rev-list", "--all", "--objects").decode().splitlines()]
    batch = git("cat-file", "--batch", data="\n".join(ids).encode() + b"\n")
    at = 0
    while at < len(batch):
        nl = batch.index(b"\n", at)
        _sha, kind, size = batch[at:nl].split()
        size = int(size)
        yield kind.decode(), batch[nl + 1:nl + 1 + size]
        at = nl + 1 + size + 1


def main():
    problems = []
    email = git("config", "user.email").decode().strip()
    needles = identifiers()
    # file names ever committed
    for name in sorted({n for n in git("log", "--all", "--name-only", "--format=").decode().split() if n}):
        if name == "config.json" or name.startswith(("output/", "dist/")):
            problems.append("%s is in the history: it must never be published" % name)
        if name.lower().endswith((".wav", ".png", ".apng", ".gif", ".zip", ".nus3audio", ".nutexb", ".nuanmb",
                                  ".numshb", ".arc", ".udvm", ".udva", ".udvt")):
            problems.append("%s is in the history: game data, or made from it" % name)
    for kind, data in objects():
        if kind == "commit":
            header, _, message = data.partition(b"\n\n")
            for line in header.splitlines():
                if line.startswith((b"author ", b"committer ")) and not line.rstrip().endswith(b"+0000"):
                    problems.append("a commit's time is not in UTC (it shows your time zone): %s"
                                    % line.decode(errors="replace").rsplit(">", 1)[-1].strip())
            text = message
        elif kind == "blob":
            text = data
            if data.startswith(GAME_MAGICS):
                problems.append("a file in the history begins as game data or converted data (%r)" % data[:8])
            if len(data) > BIG:
                problems.append("a file in the history is %d bytes: too big for source code" % len(data))
            for m in HEX_KEY.finditer(data):
                problems.append("a file in the history holds a long hex string (the form keys take): %s..."
                                % m.group(0)[:8].decode())
        else:
            continue
        for label, pattern in needles.items():
            m = pattern.search(text)
            if m:
                context = text[max(0, m.start() - 30):m.end() + 30].decode(errors="replace").replace("\n", " ")
                problems.append("this computer's %s appears in the history: ...%s..." % (label, context))
        if email and email.encode() in text:
            problems.append("your git email appears in a file or a commit message (not just as the author)")
    problems = sorted(set(problems))
    if problems:
        print("Not ready to publish:")
        for p in problems:
            print("  - " + p)
        sys.exit(1)
    commits = git("rev-list", "--count", "--all").decode().strip()
    print("Ready to publish: %s commits checked; your git name and email appear only as the commits' author." % commits)


if __name__ == "__main__":
    main()
