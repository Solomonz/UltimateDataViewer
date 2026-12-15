#!/usr/bin/env python3
"""Make a zip of this project to share: exactly the files git tracks at HEAD, nothing else.

    python tools/package.py            -> dist/UltimateDataViewer-<version>.zip

Left out by construction: the git history (it records the author), config.json (paths on this machine), output/
(the game's data, which is not yours to share), and anything else git does not track. Every entry gets the same
fixed date and plain permissions, and the zip has no comment, so it says nothing about when or where it was made.
Before writing, the files are checked for this computer's home folder, user name and git email; the zip is not
made if any of them appears.
"""
import io
import os
import subprocess
import sys
import tarfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXED_DATE = (1980, 1, 1, 0, 0, 0)


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True).stdout


def identifiers():
    """Strings that would identify whoever runs this: their home folder, user name, git name and email."""
    out = {os.path.expanduser("~")}
    try:
        import pwd
        out.add("/home/" + pwd.getpwuid(os.getuid()).pw_name + "/")
    except (ImportError, KeyError):
        pass
    for key in ("user.email", "user.name"):
        try:
            value = git("config", key).decode().strip()
        except subprocess.CalledProcessError:
            value = ""
        if value:
            out.add(value)
    return {s for s in out if s and len(s) > 3}


def main():
    if git("status", "--porcelain", "--untracked-files=no").strip():
        print("note: uncommitted changes are not included (the zip is made from the last commit)")
    version = "0.0.0"
    for line in git("show", "HEAD:pyproject.toml").decode().splitlines():
        if line.startswith("version"):
            version = line.split("=", 1)[1].strip().strip('"')
    name = "UltimateDataViewer-%s" % version
    tar = tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", "HEAD")))
    members = [m for m in tar.getmembers() if m.isfile()]
    for m in members:
        if m.name == "config.json" or m.name.startswith("output/"):
            sys.exit("refusing: %s is tracked by git, and must not be shared" % m.name)
    found = []
    needles = identifiers()
    for m in members:
        text = tar.extractfile(m).read()
        for needle in needles:
            if needle.encode() in text:
                found.append(m.name)
    if found:
        sys.exit("refusing: something that identifies you appears in %s" % ", ".join(sorted(set(found))))
    os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
    path = os.path.join(ROOT, "dist", name + ".zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for m in sorted(members, key=lambda m: m.name):
            info = zipfile.ZipInfo("%s/%s" % (name, m.name), FIXED_DATE)
            info.external_attr = (0o100755 if m.mode & 0o111 else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            z.writestr(info, tar.extractfile(m).read())
    print("%s: %d files, %d bytes" % (os.path.relpath(path, ROOT), len(members), os.path.getsize(path)))


if __name__ == "__main__":
    main()
