# SPDX-License-Identifier: GPL-3.0-or-later
"""zstd decompression: Python 3.14's own module, or the zstandard package on older versions."""
try:
    from compression.zstd import ZstdError as _Error
    from compression.zstd import decompress as _decompress

    def zstd_decompress(data):
        return _decompress(data)
except ImportError:
    try:
        import zstandard as _zstandard
        _Error = _zstandard.ZstdError

        def zstd_decompress(data):
            # (the game's frames do not always record their size: stream them)
            return _zstandard.ZstdDecompressor().decompressobj().decompress(data)
    except ImportError:
        _Error = Exception

        def zstd_decompress(data):
            raise RuntimeError("Reading the game's files needs Python 3.14 or later, or the zstandard package "
                               "(pip install zstandard).")

ZstdError = _Error
