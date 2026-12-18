# SPDX-License-Identifier: GPL-3.0-or-later
"""Reader for Super Smash Bros. Ultimate's data.arc: find files by path or hash, list a load group's files, read them.

data.arc keeps no names, only hash40s of them. Its header points to a zstd-compressed file table; in that table a
path's hash picks a bucket, a binary search in the bucket finds the path's entry, and the entry leads through file
info -> info-to-data -> folder offset + file data to where the bytes are and whether they are compressed (zstd).
Only the table form of the game's later versions (version 13.0.5 among them) is read.
"""
import struct

from .compress import zstd_decompress
from .hashing import LOW40, hash40

MAGIC = 0xABCDEF9876543210
REGIONAL = 0x8000          # a file with one variant per region (text, voices): the first is read


class ArcError(Exception):
    pass


class FileRef:
    """A file found in the table: its path, extension, folder and name hashes (names are not stored)."""
    __slots__ = ("index", "path", "ext", "parent", "name")

    def __init__(self, index, path, ext, parent, name):
        self.index, self.path, self.ext, self.parent, self.name = index, path, ext, parent, name


class Arc:
    def __init__(self, source):
        self.read = source.read
        head = self.read(0, 0x38)
        magic, _stream, self.file_section, _shared, table_at, _search, _patch = struct.unpack("<7Q", head)
        if magic != MAGIC:
            raise ArcError("This is not the game's data.arc (it does not begin as data.arc does)")
        start, full_size, stored_size, _ = struct.unpack("<4I", self.read(table_at, 16))
        if start != 0x10:
            raise ArcError("This data.arc keeps its file table in an early form; dump the game with its latest update")
        t = zstd_decompress(self.read(table_at + start, stored_size))
        if len(t) != full_size:
            raise ArcError("data.arc's file table did not decompress whole: the copy may be damaged")
        self.t = t
        (_size, n_paths, n_info_indices, n_dirs, n_offsets_1, n_child_hashes, n_infos, n_info_to_datas, n_datas,
         n_offsets_2, n_datas_2) = struct.unpack_from("<11I", t, 0)
        (self.regions, _r2, _pad, self.version, extra_dirs, _e1, _e2, extra_infos, extra_info_to_datas,
         extra_datas) = struct.unpack_from("<BBHIIIIIII", t, 56)
        at = 0x58 + self.regions * 12
        n_quick, n_stream_hashes, n_stream_indices, n_stream_datas = struct.unpack_from("<4I", t, at)
        at += 16 + n_quick * 12 + n_stream_hashes * (8 + 12) + n_stream_indices * 4 + n_stream_datas * 16
        n_hash_entries, self.n_buckets = struct.unpack_from("<2I", t, at)
        self.buckets_at = at + 8
        at = self.buckets_at + self.n_buckets * 8
        self.tables = {}
        for name, count, size in (("hash_to_path", n_hash_entries, 8), ("paths", n_paths, 32),
                                  ("info_indices", n_info_indices, 8), ("dir_hashes", n_dirs, 8),
                                  ("dirs", n_dirs, 0x34),
                                  ("folder_offsets", n_offsets_1 + n_offsets_2 + extra_dirs, 0x1C),
                                  ("child_hashes", n_child_hashes, 8),
                                  ("infos", n_infos + n_datas_2 + extra_infos, 16),
                                  ("info_to_datas", n_info_to_datas + n_datas_2 + extra_info_to_datas, 12),
                                  ("datas", n_datas + n_datas_2 + extra_datas, 16)):
            self.tables[name] = (at, count, size)
            at += count * size
        if at > len(t):
            raise ArcError("data.arc's file table is shorter than its own counts: the copy may be damaged")

    @property
    def version_text(self):
        v = self.version
        return "%d.%d.%d" % (v >> 16, (v >> 8) & 0xFF, v & 0xFF)

    def _entry(self, table, index, fmt):
        at, count, size = self.tables[table]
        if not 0 <= index < count:
            raise ArcError("data.arc's %s table has no entry %d: the copy may be damaged" % (table, index))
        return struct.unpack_from(fmt, self.t, at + index * size)

    def _search(self, table, h):
        """Index of the entry whose low 40 bits are h in a sorted hash table's range, or None."""
        at, count, _ = self.tables[table]
        lo, hi = 0, count
        while lo < hi:
            mid = (lo + hi) // 2
            v = struct.unpack_from("<Q", self.t, at + mid * 8)[0]
            if v & LOW40 == h:
                return v >> 40
            if v & LOW40 < h:
                lo = mid + 1
            else:
                hi = mid
        return None

    def path_index(self, path):
        """The path table's index of a file (a path, or its hash40), or None if it is not in the archive."""
        h = path & LOW40 if isinstance(path, int) else hash40(path)
        start, count = struct.unpack_from("<2I", self.t, self.buckets_at + (h % self.n_buckets) * 8)
        at = self.tables["hash_to_path"][0]
        lo, hi = start, start + count
        while lo < hi:
            mid = (lo + hi) // 2
            v = struct.unpack_from("<Q", self.t, at + mid * 8)[0]
            if v & LOW40 == h:
                return v >> 40
            if v & LOW40 < h:
                lo = mid + 1
            else:
                hi = mid
        return None

    def ref(self, index):
        path, ext, parent, name = self._entry("paths", index, "<4Q")
        return FileRef(index, path & LOW40, ext & LOW40, parent & LOW40, name & LOW40)

    def where(self, index):
        """(offset in data.arc, stored size, size, compressed) of the file at a path table index."""
        word = self._entry("paths", index, "<Q")[0]
        info = self._entry("info_indices", word >> 40, "<2I")[1]
        _path, _indice, to_data, flags = self._entry("infos", info, "<4I")
        if flags & REGIONAL:
            to_data += 1
        folder, data, _ = self._entry("info_to_datas", to_data, "<3I")
        folder_offset = self._entry("folder_offsets", folder, "<Q")[0]
        in_folder, stored, size, data_flags = self._entry("datas", data, "<4I")
        return self.file_section + folder_offset + in_folder * 4, stored, size, bool(data_flags & 3)

    def read_index(self, index):
        offset, stored, size, compressed = self.where(index)
        data = self.read(offset, stored)
        if compressed:
            data = zstd_decompress(data)
        if len(data) != size:
            raise ArcError("A file read from data.arc has %d bytes, its table entry says %d" % (len(data), size))
        return data

    def exists(self, path):
        return self.path_index(path) is not None

    def get(self, path):
        """A file's bytes by path (or hash40), or None."""
        index = self.path_index(path)
        return None if index is None else self.read_index(index)

    def group(self, folder):
        """The files of a load group ("fighter/mario/c00": one costume's models, motions, sounds...), as FileRefs."""
        index = self._search("dir_hashes", hash40(folder.rstrip("/")))
        if index is None:
            return []
        fields = self._entry("dirs", index, "<QQQIIIIIII")
        first, count = fields[5], fields[6]
        out = []
        for i in range(first, first + count):
            path_index = self._entry("infos", i, "<4I")[0]
            out.append(self.ref(path_index))
        return out
