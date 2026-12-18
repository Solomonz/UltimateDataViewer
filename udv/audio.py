# SPDX-License-Identifier: GPL-3.0-or-later
"""Fighters' sounds. The game keeps each fighter's sound effects in sound/bank/fighter/se_<fighter>.nus3audio and its
voice in sound/bank/fighter_voice/vc_<fighter>.nus3audio (a costume can have its own: vc_<fighter>_c01...).

A .nus3audio is "NUS3", a u32 size, then sections: "AUDIINDX" (8-character tag; u32 size, u32 sound count), "TNID"
(sound ids), "NMOF" (where each sound's name is), "ADOF" (where each sound's data is: u32 offset, u32 size), "TNNM"
(the names), "JUNK" (padding), "PACK" (the data). An entry can be empty.

Each sound is an "IDSP": big-endian u32s from 0x08: channels, sample rate, sample count, loop start, loop end,
interleave (bytes, 0x10), where the channel headers are (0x40), their size (0x60), where the data is, its size per
channel. A channel header is a DSP ADPCM header: sample count, nibble count, rate, loop flag, format, loop start/end,
current address, 16 coefficients (s16) at 0x1C, gain, the first frame's predictor/scale and the history at 0x3E.
The channels' data alternates in blocks of the interleave's size.

DSP ADPCM: frames of 8 bytes, a predictor/scale byte then 14 four-bit samples; each sample is
(nibble * 2^scale * 2048 + 1024 + c1 * hist1 + c2 * hist2) >> 11, clamped to 16 bits, with (c1, c2) the predictor's
pair of coefficients.
"""
import os
import struct
import sys
import wave
from array import array


class AudioError(Exception):
    pass


def bank_sounds(data):
    """[(name, sound bytes)] of a .nus3audio, in its order (empty entries left out)."""
    if data[:4] != b"NUS3":
        raise AudioError("not a sound bank (.nus3audio)")
    at, sections = 8, {}
    while at + 8 <= len(data):
        tag = data[at:at + 4]
        if tag == b"AUDI":
            tag, size, body = data[at:at + 8], struct.unpack_from("<I", data, at + 8)[0], at + 12
        else:
            size, body = struct.unpack_from("<I", data, at + 4)[0], at + 8
        sections[tag] = (body, size)
        at = body + size
    for need in (b"AUDIINDX", b"NMOF", b"ADOF"):
        if need not in sections:
            raise AudioError("a sound bank without its %s section" % need.decode())
    count = struct.unpack_from("<I", data, sections[b"AUDIINDX"][0])[0]
    out = []
    for i in range(count):
        name_at = struct.unpack_from("<I", data, sections[b"NMOF"][0] + 4 * i)[0]
        offset, size = struct.unpack_from("<II", data, sections[b"ADOF"][0] + 8 * i)
        name = data[name_at:data.index(b"\0", name_at)].decode("ascii", "replace")
        if size:
            out.append((name, data[offset:offset + size]))
    return out


def idsp_info(data):
    if data[:4] != b"IDSP":
        raise AudioError("not an IDSP sound")
    (channels, rate, samples, loop_start, loop_end, interleave, heads_at, head_size, data_at,
     channel_size) = struct.unpack_from(">10I", data, 8)
    return {"channels": channels, "rate": rate, "samples": samples, "loop": [loop_start, loop_end] if loop_end else None,
            "interleave": interleave, "heads_at": heads_at, "head_size": head_size, "data_at": data_at,
            "channel_size": channel_size}


def _decode_channel(stream, coefs, hist1, hist2, samples):
    out = array("h", bytes(2 * samples))
    k = 0
    for frame in range(0, len(stream) - 7, 8):
        if k >= samples:
            break
        ps = stream[frame]
        scale = 1 << (ps & 0x0F)
        c1 = coefs[(ps >> 4) * 2 & 0x0E]
        c2 = coefs[((ps >> 4) * 2 & 0x0E) + 1]
        for b in stream[frame + 1:frame + 8]:
            for n in (b >> 4, b & 0x0F):
                if n >= 8:
                    n -= 16
                s = ((n * scale) << 11) + 1024 + c1 * hist1 + c2 * hist2
                s >>= 11
                if s > 32767:
                    s = 32767
                elif s < -32768:
                    s = -32768
                if k < samples:
                    out[k] = s
                    k += 1
                hist2, hist1 = hist1, s
    return out


def idsp_to_pcm(data):
    """(info, 16-bit PCM samples, channels interleaved) of an IDSP sound."""
    info = idsp_info(data)
    ch, n, step = info["channels"], info["samples"], info["interleave"]
    if ch < 1 or ch > 8 or not step:
        raise AudioError("an IDSP sound with %d channels and interleave %d" % (ch, step))
    size = info["channel_size"]
    channels = []
    for c in range(ch):
        head = info["heads_at"] + c * info["head_size"]
        coefs = struct.unpack_from(">16h", data, head + 0x1C)
        hist1, hist2 = struct.unpack_from(">hh", data, head + 0x40)
        if ch == 1:
            stream = data[info["data_at"]:info["data_at"] + size]
        else:                               # (blocks of `step` bytes, channel after channel, then the next blocks)
            stream = b"".join(data[info["data_at"] + (b * ch + c) * step:info["data_at"] + (b * ch + c + 1) * step]
                              for b in range((size + step - 1) // step))
        channels.append(_decode_channel(stream, coefs, hist1, hist2, n))
    if ch == 1:
        pcm = channels[0]
    else:
        pcm = array("h", bytes(2 * n * ch))
        for c in range(ch):
            pcm[c::ch] = channels[c]
    if sys.byteorder != "little":
        pcm.byteswap()
    return info, pcm


def write_wav(path, info, pcm):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp%d" % os.getpid()
    with wave.open(tmp, "wb") as w:
        w.setnchannels(info["channels"])
        w.setsampwidth(2)
        w.setframerate(info["rate"])
        w.writeframes(pcm.tobytes())
    os.replace(tmp, path)
