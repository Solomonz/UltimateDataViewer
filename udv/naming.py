# SPDX-License-Identifier: GPL-3.0-or-later
"""Names for the files of a load group. data.arc stores only hashes; a file's name is found by trying the names it
could have: the fixed names of model and motion files, the name an animation file carries inside itself, and the
texture names its folder's materials ask for (added by the caller)."""
import struct

from .hashing import hash40

FIXED = ("model.numdlb", "model.numshb", "model.nusktb", "model.numatb", "model.nuhlpb", "model.numshexb",
         "model.nusrcmdlb", "model.xmb", "model.nuanmb", "model.adjb", "motion_list.bin", "update.prc")
EXTENSIONS = ("nuanmb", "numdlb", "numshb", "nusktb", "numatb", "nuhlpb", "numshexb", "nusrcmdlb", "xmb", "nutexb",
              "bin", "prc", "stprm", "stdat", "nus3audio", "nus3bank", "tonelabel", "eff", "arc", "bntx", "lc", "adjb",
              "nufxlb", "shpc", "shpcanim", "sqb", "nro", "nrr", "h264", "webm", "csv", "xml", "txt")
FIXED_BY_HASH = {hash40(n): n for n in FIXED}
EXT_BY_HASH = {hash40(e): e for e in EXTENSIONS}


def ssbh_name(data):
    """The name a native model/animation file (SSBH) records for itself ("A00Wait1.nuanmx"), or None."""
    if len(data) < 0x28 or data[:4] != b"HBSS":
        return None
    at = 0x18 + (8 if data[0x10:0x14] == b"MINA" else 0)      # (an animation: after its frame count and flags)
    rel = struct.unpack_from("<Q", data, at)[0]
    if not rel or at + rel >= len(data):
        return None
    end = data.find(b"\0", at + rel)
    try:
        return data[at + rel:end].decode("ascii")
    except UnicodeDecodeError:
        return None


def animation_file_name(data):
    """An animation file's own name as its file name: "A00Wait1.nuanmx" -> "a00wait1.nuanmb"."""
    name = ssbh_name(data)
    if not name or data[0x10:0x14] != b"MINA":
        return None
    return name.rsplit(".", 1)[0].lower() + ".nuanmb"


def name_of(ref, data=None, extra=None):
    """A file's name: known (fixed, an animation's own, or one of `extra`: {hash40: name}), else <hash>.<extension>."""
    if ref.name in FIXED_BY_HASH:
        return FIXED_BY_HASH[ref.name]
    if extra and ref.name in extra:
        return extra[ref.name]
    if data is not None:
        guess = animation_file_name(data)
        if guess and hash40(guess) == ref.name:
            return guess
    return "%010x.%s" % (ref.name, EXT_BY_HASH.get(ref.ext, "%010x" % ref.ext))
