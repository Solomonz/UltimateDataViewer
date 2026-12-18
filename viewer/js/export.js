// SPDX-License-Identifier: GPL-3.0-or-later
// Exporting an animation as sprites: the distinct frames as PNGs on one shared canvas, an animated PNG with the
// exact timing, a timeline (JSON) and the sprite flow (text), in one zip.
import { crc32, makeZip } from './zip.js';

function chunk(type, data) {
  const out = new Uint8Array(12 + data.length);
  const dv = new DataView(out.buffer);
  dv.setUint32(0, data.length);
  for (let i = 0; i < 4; i++) out[4 + i] = type.charCodeAt(i);
  out.set(data, 8);
  dv.setUint32(8 + data.length, crc32(out.subarray(4, 8 + data.length)));
  return out;
}

function chunks(png) {
  const out = [];
  const dv = new DataView(png.buffer, png.byteOffset, png.byteLength);
  for (let at = 8; at < png.length;) {
    const len = dv.getUint32(at);
    out.push({ type: String.fromCharCode(...png.subarray(at + 4, at + 8)), data: png.subarray(at + 8, at + 8 + len) });
    at += 12 + len;
  }
  return out;
}

// frames: [Uint8Array PNG], all the same size; delays in 1/60 s
export function makeApng(frames, delays) {
  const parts = [frames[0].subarray(0, 8)];
  const first = chunks(frames[0]);
  parts.push(chunk('IHDR', first.find(c => c.type === 'IHDR').data));
  const ihdr = first.find(c => c.type === 'IHDR').data;
  const ac = new DataView(new ArrayBuffer(8));
  ac.setUint32(0, frames.length); ac.setUint32(4, 0);
  parts.push(chunk('acTL', new Uint8Array(ac.buffer)));
  let seq = 0;
  frames.forEach((png, i) => {
    const fc = new DataView(new ArrayBuffer(26));
    fc.setUint32(0, seq++); fc.setUint32(4, new DataView(ihdr.buffer, ihdr.byteOffset).getUint32(0));
    fc.setUint32(8, new DataView(ihdr.buffer, ihdr.byteOffset).getUint32(4));
    fc.setUint32(12, 0); fc.setUint32(16, 0); fc.setUint16(20, delays[i]); fc.setUint16(22, 60);
    fc.setUint8(24, 0); fc.setUint8(25, 0);
    parts.push(chunk('fcTL', new Uint8Array(fc.buffer)));
    for (const c of chunks(png).filter(c => c.type === 'IDAT')) {
      if (i === 0) { parts.push(chunk('IDAT', c.data)); continue; }
      const d = new Uint8Array(4 + c.data.length);
      new DataView(d.buffer).setUint32(0, seq++);
      d.set(c.data, 4);
      parts.push(chunk('fdAT', d));
    }
  });
  parts.push(chunk('IEND', new Uint8Array(0)));
  const total = parts.reduce((s, p) => s + p.length, 0);
  const out = new Uint8Array(total);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

async function encodePng(pixels, width, height) {
  const canvas = new OffscreenCanvas(width, height);
  canvas.getContext('2d').putImageData(new ImageData(pixels, width, height), 0, 0);
  return new Uint8Array(await (await canvas.convertToBlob({ type: 'image/png' })).arrayBuffer());
}

function crop(pixels, width, box) {
  const [x0, y0, x1, y1] = box, w = x1 - x0, h = y1 - y0;
  const out = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) out.set(pixels.subarray(((y0 + y) * width + x0) * 4, ((y0 + y) * width + x1) * 4), y * w * 4);
  return out;
}

function alphaBox(pixels, width, height) {
  let x0 = width, y0 = height, x1 = -1, y1 = -1;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (pixels[(y * width + x) * 4 + 3]) {
        if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      }
    }
  }
  return x1 < 0 ? null : [x0, y0, x1 + 1, y1 + 1];
}

// job: {name, frames, segments: [[start, length, sprite]], render(frame, width, height) -> pixels, size: [w, h],
//       origin: [x, y] (the fighter's position in the full render, px), pxPerUnit, flow (text), progress(done, all)}
export async function exportSprites(job) {
  const [W, H] = job.size;
  const sprites = [...new Set(job.segments.map(s => s[2]))];
  const firstFrame = new Map();
  for (const [start, , sprite] of job.segments) if (!firstFrame.has(sprite)) firstFrame.set(sprite, start);
  // pass 1: the union of what every sprite covers, so all share one canvas
  let box = null;
  for (let i = 0; i < sprites.length; i++) {
    const b = alphaBox(job.render(firstFrame.get(sprites[i]), W, H), W, H);
    if (b) box = box ? [Math.min(box[0], b[0]), Math.min(box[1], b[1]), Math.max(box[2], b[2]), Math.max(box[3], b[3])] : b;
    job.progress?.(i + 1, sprites.length * 2);
    await new Promise(r => setTimeout(r));
  }
  if (!box) throw new Error('Nothing is visible in this animation.');
  const pad = 2;
  box = [Math.max(0, box[0] - pad), Math.max(0, box[1] - pad), Math.min(W, box[2] + pad), Math.min(H, box[3] + pad)];
  const w = box[2] - box[0], h = box[3] - box[1];
  // pass 2: the sprites, cropped to that canvas
  const files = [], pngs = new Map(), number = new Map();
  for (let i = 0; i < sprites.length; i++) {
    const pixels = crop(job.render(firstFrame.get(sprites[i]), W, H), W, box);
    const png = await encodePng(pixels, w, h);
    const file = `${String(i).padStart(2, '0')}.png`;
    pngs.set(sprites[i], png);
    number.set(sprites[i], i);
    files.push({ name: `${job.name}/${file}`, data: png });
    job.progress?.(sprites.length + i + 1, sprites.length * 2);
    await new Promise(r => setTimeout(r));
  }
  const runs = job.segments.map(([start, frames, sprite]) => ({ sprite: number.get(sprite), start, frames }));
  files.push({ name: `${job.name}/${job.name}.apng`, data: makeApng(runs.map(r => pngs.get(sprites[r.sprite])),
                                                                     runs.map(r => r.frames)) });
  const timeline = { animation: job.name, fps: 60, frames: job.frames, size: [w, h],
                     origin: [+(job.origin[0] - box[0]).toFixed(2), +(job.origin[1] - box[1]).toFixed(2)],
                     pixels_per_unit: job.pxPerUnit, sprites: sprites.map((_, i) => `${String(i).padStart(2, '0')}.png`),
                     timeline: runs };
  files.push({ name: `${job.name}/timeline.json`, data: new TextEncoder().encode(JSON.stringify(timeline, null, 1)) });
  files.push({ name: `${job.name}/flow.txt`, data: new TextEncoder().encode(job.flow) });
  return makeZip(files);
}
