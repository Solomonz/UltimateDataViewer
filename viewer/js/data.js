// SPDX-License-Identifier: GPL-3.0-or-later
// Loading what `udv convert` wrote: JSON files, and containers (4-byte magic, u32 header length, JSON header, data).

const cache = new Map();

export async function fetchJSON(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${url}: ${r.status} ${r.statusText}`);
  return r.json();
}

async function fetchContainer(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status} ${r.statusText}`);
  const buf = await r.arrayBuffer();
  const n = new DataView(buf).getUint32(4, true);
  const magic = String.fromCharCode(...new Uint8Array(buf, 0, 4));
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, n)));
  return { magic, header, buf, base: 8 + n, url };
}

// models and textures are kept once loaded (they are shared and reused); animations are not (there are tens of
// thousands, and one is cheap to fetch again)
export function loadContainer(url, { keep = true } = {}) {
  if (!keep) return fetchContainer(url);
  if (!cache.has(url)) {
    cache.set(url, fetchContainer(url));
    cache.get(url).catch(() => cache.delete(url));
  }
  return cache.get(url);
}

export function typed(c, ref, Type) {
  return new Type(c.buf, c.base + ref[0], ref[1] / Type.BYTES_PER_ELEMENT);
}

function valueAt(runs, f) {
  // runs: [start, length, value], in order
  let lo = 0, hi = runs.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (runs[mid][0] <= f) lo = mid; else hi = mid - 1;
  }
  return runs[lo][2];
}

export class Animation {
  constructor(c) {
    const h = c.header;
    this.name = h.name;
    this.frames = h.frames;
    this.stepped = h.stepped;
    this.segments = h.segments;
    this.distinct = h.distinct;
    this.bones = new Map();
    for (const b of h.bones) {
      this.bones.set(b.name, { compensate: b.compensate, constant: b.const ? Float32Array.from(b.const) : null,
                               data: b.data ? typed(c, b.data, Float32Array) : null });
    }
    this.visibility = h.visibility;
    this.materials = h.materials;
  }

  // scale xyz, rotation xyzw, translation xyz of a bone at a frame, or null when the animation leaves it alone
  transform(bone, f) {
    const b = this.bones.get(bone);
    if (!b) return null;
    if (b.constant) return b.constant;
    const i = Math.min(Math.max(f, 0), this.frames - 1) * 10;
    return b.data.subarray(i, i + 10);
  }

  compensates(bone) {
    const b = this.bones.get(bone);
    return b ? b.compensate : 0;
  }

  visibleAt(f) {
    const out = new Map();
    for (const v of this.visibility) out.set(v.name, valueAt(v.runs, f));
    return out;
  }

  materialAt(f) {
    const out = new Map();
    for (const m of this.materials) out.set(`${m.material}\u0000${m.param}`, valueAt(m.runs, f));
    return out;
  }

  segmentAt(f) {
    let lo = 0, hi = this.segments.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.segments[mid][0] <= f) lo = mid; else hi = mid - 1;
    }
    return lo;
  }
}
