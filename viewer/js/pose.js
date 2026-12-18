// SPDX-License-Identifier: GPL-3.0-or-later
// Posing a skeleton: bone transforms of an animation frame -> world matrices -> skinning matrices.
import { compose, identity, multiply } from './math.js';

export class Skeleton {
  constructor(bones) {
    this.names = bones.map(b => b.name);
    this.parents = bones.map(b => b.parent);
    this.local = bones.map(b => Float32Array.from(b.local));        // rest pose, column-major as stored
    this.invWorld = bones.map(b => Float32Array.from(b.inv_world));
    this.restWorld = bones.map(b => Float32Array.from(b.world));
    this.index = new Map(this.names.map((n, i) => [n, i]));
    // an order in which every parent comes before its children (the file does not promise one)
    this.order = [];
    const seen = new Uint8Array(bones.length);
    const visit = i => {
      if (seen[i]) return;
      seen[i] = 1;
      if (this.parents[i] >= 0) visit(this.parents[i]);
      this.order.push(i);
    };
    for (let i = 0; i < bones.length; i++) visit(i);
  }

  // world matrices for an animation frame (anim may be null: the rest pose)
  world(anim, frame, { rootMotion = false } = {}) {
    const n = this.names.length;
    const world = new Array(n);
    const scales = new Array(n);
    const local = new Float32Array(16);
    for (const i of this.order) {
      const name = this.names[i];
      const t = anim ? anim.transform(name, frame) : null;
      if (t) {
        let tx = t[7], ty = t[8], tz = t[9];
        if (name === 'Trans' && !rootMotion) tx = ty = tz = 0;
        compose([t[0], t[1], t[2]], [t[3], t[4], t[5], t[6]], [tx, ty, tz], local);
        scales[i] = [t[0], t[1], t[2]];
        const p = this.parents[i];
        if (p >= 0 && anim.compensates(name) && scales[p]) {
          // scale compensation: the parent's scale moves this bone but does not scale it
          for (let c = 0; c < 3; c++) for (let r = 0; r < 3; r++) local[c * 4 + r] /= scales[p][r];
        }
      } else {
        local.set(this.local[i]);
        scales[i] = null;
      }
      const p = this.parents[i];
      world[i] = p >= 0 ? multiply(world[p], local) : Float32Array.from(local);
    }
    return world;
  }

  // 3 rows of a 3x4 matrix per bone (texels of the bone texture), plus an identity slot at the end
  skinRows(world, out) {
    const n = this.names.length;
    const rows = out && out.length === (n + 1) * 12 ? out : new Float32Array((n + 1) * 12);
    const m = new Float32Array(16);
    for (let i = 0; i < n; i++) {
      multiply(world[i], this.invWorld[i], m);
      for (let r = 0; r < 3; r++) {
        rows[i * 12 + r * 4] = m[r]; rows[i * 12 + r * 4 + 1] = m[4 + r];
        rows[i * 12 + r * 4 + 2] = m[8 + r]; rows[i * 12 + r * 4 + 3] = m[12 + r];
      }
    }
    const id = identity();
    for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) rows[n * 12 + r * 4 + c] = id[c * 4 + r];
    return rows;
  }
}

// A point skinned with the rows skinRows made (for bounds; a few vertices per mesh are enough)
export function skinPoint(rows, joints, weights, i, x, y, z, out) {
  let ox = 0, oy = 0, oz = 0;
  for (let k = 0; k < 4; k++) {
    const w = weights[i * 4 + k];
    if (!w) continue;
    const b = joints[i * 4 + k] * 12;
    ox += w * (rows[b] * x + rows[b + 1] * y + rows[b + 2] * z + rows[b + 3]);
    oy += w * (rows[b + 4] * x + rows[b + 5] * y + rows[b + 6] * z + rows[b + 7]);
    oz += w * (rows[b + 8] * x + rows[b + 9] * y + rows[b + 10] * z + rows[b + 11]);
  }
  out[0] = ox; out[1] = oy; out[2] = oz;
  return out;
}
