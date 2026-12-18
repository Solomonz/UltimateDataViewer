# SPDX-License-Identifier: GPL-3.0-or-later
"""The game names files and folders by hash40: the CRC-32 of the lower-case path, with its length in the 8 bits above."""
import zlib

LOW40 = (1 << 40) - 1


def hash40(text):
    b = text.lower().encode("utf-8")
    return (len(b) << 32) | (zlib.crc32(b) & 0xFFFFFFFF)


def hex40(h):
    return "%010x" % (h & LOW40)
