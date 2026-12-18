# SPDX-License-Identifier: GPL-3.0-or-later
"""Where data.arc's bytes come from. Each source gives read(offset, size) over data.arc itself:

  data_arc             the file data.arc, as dumped from the game's RomFS
  opensmash_romfs_cfg  an OpenSmash install's dump/modules/romfs.cfg: the RomFS image OpenSmash reads, either one
                       file ("<file>\\n<offset>") or pieced together from several by a layer map ("layered\\n<map>\\n
                       <source>..."), with data.arc found inside it

Nothing here decrypts: an OpenSmash install that reads the game's encrypted files in place (romfs.crypt) is refused.
"""
import bisect
import os
import struct


class SourceError(Exception):
    pass


class FileSource:
    """Bytes of one file from `base` on."""

    def __init__(self, path, base=0):
        if not os.path.isfile(path):
            raise SourceError("No such file: %s" % path)
        self.path, self.base = path, base
        self.f = open(path, "rb")

    def read(self, offset, size):
        self.f.seek(self.base + offset)
        data = self.f.read(size)
        if len(data) != size:
            raise SourceError("%s ends before byte %d" % (self.path, self.base + offset + size))
        return data


class OffsetSource:
    def __init__(self, inner, base):
        self.inner, self.base = inner, base

    def read(self, offset, size):
        return self.inner.read(self.base + offset, size)


LAYER_MAGIC = b"SSBUROM1"
LAYER_ZERO = 0xFFFFFFFF


class LayeredImage:
    """An image made of pieces of other files. The layer map: magic, u64 image size, u32 piece count, u32 0, then per
    piece u64 start in the image, u64 offset in its file, u32 file number (LAYER_ZERO: zeros), u32 0."""

    def __init__(self, map_path, paths):
        with open(map_path, "rb") as f:
            data = f.read()
        if data[:8] != LAYER_MAGIC:
            raise SourceError("%s is not a layer map" % map_path)
        self.size, count, _ = struct.unpack_from("<QII", data, 8)
        self.pieces = [(start, source, offset) for start, offset, source, _ in
                       struct.iter_unpack("<QQII", data[24:24 + count * 24])]
        self.starts = [p[0] for p in self.pieces]
        for p in paths:
            if not os.path.isfile(p):
                raise SourceError("No such file: %s" % p)
        self.files = [open(p, "rb") for p in paths]

    def read(self, offset, size):
        out = bytearray()
        k = bisect.bisect_right(self.starts, offset) - 1
        while size > 0 and 0 <= k < len(self.pieces):
            start, source, piece_offset = self.pieces[k]
            end = self.starts[k + 1] if k + 1 < len(self.pieces) else self.size
            n = min(size, end - offset)
            if source == LAYER_ZERO:
                out += bytes(n)
            else:
                f = self.files[source]
                f.seek(piece_offset + offset - start)
                out += f.read(n)
            offset += n
            size -= n
            k += 1
        if size:
            raise SourceError("read past the end of the game's RomFS image")
        return bytes(out)


def romfs_root_file(image, name):
    """(offset, size) of a file in the root folder of a RomFS image (Nintendo's RomFS layout)."""
    header = image.read(0, 0x50)
    (header_size, _dho, _dhs, dirs_at, dirs_size, _fho, _fhs, files_at, files_size,
     data_at) = struct.unpack("<10Q", header)
    if header_size != 0x50:
        raise SourceError("The game's RomFS image does not begin as a RomFS does")
    dirs = image.read(dirs_at, dirs_size)
    files = image.read(files_at, files_size)
    first_file = struct.unpack_from("<6I", dirs, 0)[3]          # the root folder's first file
    at = first_file
    while at != 0xFFFFFFFF:
        _parent, sibling, offset, size, _hash, name_len = struct.unpack_from("<IIQQII", files, at)
        if files[at + 0x20:at + 0x20 + name_len].decode("utf-8", "replace") == name:
            return data_at + offset, size
        at = sibling
    raise SourceError("There is no %s in the game's RomFS image" % name)


def open_opensmash(cfg_path):
    folder = os.path.dirname(os.path.abspath(cfg_path))
    if os.path.exists(os.path.join(folder, "romfs.crypt")):
        raise SourceError("This OpenSmash install reads the game's encrypted files in place, which this tool does "
                          "not do. Set \"data_arc\" to a data.arc instead.")
    with open(cfg_path, encoding="utf-8-sig") as f:
        lines = [line.strip() for line in f.read().splitlines() if line.strip()]

    def full(p):
        return p if os.path.isabs(p) else os.path.join(folder, p)

    if not lines:
        raise SourceError("%s is empty" % cfg_path)
    if lines[0] == "layered":
        image = LayeredImage(full(lines[1]), [full(p) for p in lines[2:]])
    else:
        image = FileSource(full(lines[0]), int(lines[1]))
    offset, _size = romfs_root_file(image, "data.arc")
    return OffsetSource(image, offset)


def open_source(source):
    """read(offset, size) over data.arc, from the "source" of config.load()."""
    if "data_arc" in source:
        return FileSource(source["data_arc"])
    return open_opensmash(source["opensmash_romfs_cfg"])
