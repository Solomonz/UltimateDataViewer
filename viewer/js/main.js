// SPDX-License-Identifier: GPL-3.0-or-later
// The viewer: pick a converted fighter, costume, model and animation; play, step and inspect it; export sprites.
import { Animation, fetchJSON, loadContainer } from './data.js';
import { exportSprites } from './export.js';
import { lookAt, ortho, transformPoint } from './math.js';
import { skinPoint } from './pose.js';
import { Renderer } from './render.js';

const $ = id => document.getElementById(id);
const DATA = 'data/';
const FPS = 60;
const SHADES = ['#14160f', '#4a5040', '#6c7460', '#8b3a2c', '#2f5d62', '#6a4d7a', '#7a6a2b', '#3b5a37'];

const state = {
  index: null, fighter: null, costume: null, kind: 'body', meta: null, anim: null, main: null, props: [],
  frame: 0, playing: true, speed: 1, rootMotion: false, showProps: true, lit: true, bones: false,
  segments: [], stepped: false, distinct: 0,
  yaw: 0, pitch: 0, zoom: 10, target: [0, 8, 0], overrides: new Map(), token: 0,
  choice: new Map(),        // group of interchangeable meshes -> the member shown ('' = all)
  mode: '3d',               // '2d': flat, as the game's own 2-D look and the flat sprites; '3d': lit and textured
};
const models = new Map();
let renderer;

function message(text) {
  $('message').hidden = !text;
  $('message').textContent = text || '';
}

// ------------------------------------------------------------------ loading
function modelPath(kind) {
  const per = state.fighter.models[kind];
  if (!per) return null;
  return per[state.costume] || per[state.fighter.costumes[0]] || Object.values(per)[0];
}

function gpuModel(path) {
  const url = `${DATA}${state.fighter.name}/${path}`;
  if (!models.has(url)) {
    models.set(url, (async () => {
      const c = await loadContainer(url);
      const textures = {};
      await Promise.all(Object.keys(c.header.textures).map(async id => {
        try { textures[id] = await loadContainer(`${DATA}${state.fighter.name}/textures/${id}.udvt`); } catch (e) { /* drawn without it */ }
      }));
      return renderer.model(c, textures);
    })());
  }
  return models.get(url);
}

// an animation's file for the current costume (some costumes have animations of their own)
function animationFile(meta) {
  return (meta.files && meta.files[state.costume]) || meta.file;
}

async function loadAnimation(meta) {
  return new Animation(await loadContainer(`${DATA}${state.fighter.name}/${animationFile(meta)}`, { keep: false }));
}

// ------------------------------------------------------------------ posing and drawing
// whether a mesh shows when the animation has no track for it (the fighter's defaults, else shown)
function defaultVisible(kind, short) {
  const own = ((state.fighter.costume_visibility || {})[state.costume] || {})[kind];
  const d = own || (state.fighter.visibility || {})[kind] || {};
  return short in d ? d[short] : true;
}

// interchangeable meshes the game picks one of in code (Mr. Game & Watch's Judge numbers): the groups the current
// animation shows several members of at once
function activeChoices() {
  if (!state.meta || !state.meta.choices) return [];
  const groups = ((state.fighter.choices || {})[state.kind]) || [];
  return groups.filter(g => state.meta.choices.includes(g.name));
}

function choiceFilter() {
  const hidden = new Set();
  for (const g of activeChoices()) {
    const chosen = state.choice.has(g.name) ? state.choice.get(g.name) : g.members[0];
    if (chosen) for (const m of g.members) if (m !== chosen) hidden.add(m);
  }
  return hidden;
}

function items(frame) {
  const out = [];
  const list = [{ model: state.main, anim: state.anim, main: true, kind: state.kind }];
  if (state.showProps) list.push(...state.props);
  const hidden = choiceFilter();
  for (const it of list) {
    if (!it.model) continue;
    const world = it.model.skeleton.world(it.anim, frame, { rootMotion: state.rootMotion });
    const rows = it.model.skeleton.skinRows(world);
    const vis = it.anim ? it.anim.visibleAt(Math.min(frame, it.anim.frames - 1)) : new Map();
    const mat = it.anim ? it.anim.materialAt(Math.min(frame, it.anim.frames - 1)) : new Map();
    out.push({
      model: it.model, world, rows,
      visible: s => (it.main && state.overrides.has(s)) ? state.overrides.get(s)
                  : (it.main && hidden.has(s)) ? false
                  : (vis.has(s) ? vis.get(s) : defaultVisible(it.kind, s)),
      material: (label, param) => mat.get(`${label}\u0000${param}`),
    });
  }
  return out;
}

function viewMatrix() {
  const cy = Math.cos(state.yaw), sy = Math.sin(state.yaw), cp = Math.cos(state.pitch), sp = Math.sin(state.pitch);
  const d = [-cy * cp, sp, -sy * cp];            // yaw 0, pitch 0: the game's side view (he faces right)
  const t = state.target;
  return lookAt([t[0] + d[0] * 300, t[1] + d[1] * 300, t[2] + d[2] * 300], t, [0, 1, 0]);
}

function projection(aspect) {
  const h = state.zoom, w = h * aspect;
  return ortho(-w, w, -h, h, 1, 600);
}

function draw() {
  const canvas = $('gl'), overlay = $('overlay');
  const dpr = window.devicePixelRatio || 1;
  const W = Math.max(1, Math.round(canvas.clientWidth * dpr)), H = Math.max(1, Math.round(canvas.clientHeight * dpr));
  if (canvas.width !== W || canvas.height !== H) { canvas.width = W; canvas.height = H; overlay.width = W; overlay.height = H; }
  const ctx = overlay.getContext('2d');
  ctx.clearRect(0, 0, W, H);
  if (!state.main) return;
  const view = viewMatrix(), proj = projection(W / H);
  const list = items(state.frame);
  renderer.drawCanvas(list, view, proj, { width: W, height: H, lit: state.lit, flat: state.mode === '2d' });
  // overlay: the ground line, and the skeleton
  const toScreen = p => {
    const v = transformPoint(view, ...p), c = transformPoint(proj, ...v);
    return [(c[0] + 1) / 2 * W, (1 - c[1]) / 2 * H];
  };
  ctx.lineWidth = dpr;
  ctx.strokeStyle = 'rgba(20,22,15,0.25)';
  ctx.setLineDash([4 * dpr, 4 * dpr]);
  for (const [a, b] of [[[0, 0, -400], [0, 0, 400]], [[-400, 0, 0], [400, 0, 0]]]) {
    const p = toScreen(a), q = toScreen(b);
    if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 2) { ctx.beginPath(); ctx.moveTo(...p); ctx.lineTo(...q); ctx.stroke(); }
  }
  ctx.setLineDash([]);
  if (state.bones) {
    const sk = state.main.skeleton, world = list[0].world;
    ctx.strokeStyle = '#b3402e';
    ctx.fillStyle = '#b3402e';
    for (let i = 0; i < sk.names.length; i++) {
      const p = toScreen([world[i][12], world[i][13], world[i][14]]);
      ctx.fillRect(p[0] - 1.5 * dpr, p[1] - 1.5 * dpr, 3 * dpr, 3 * dpr);
      const parent = sk.parents[i];
      if (parent < 0) continue;
      const q = toScreen([world[parent][12], world[parent][13], world[parent][14]]);
      ctx.beginPath(); ctx.moveTo(...p); ctx.lineTo(...q); ctx.stroke();
    }
  }
  updateReadout();
}

// the bounds of everything drawn over the animation's frames (a sample of vertices of a sample of frames)
function animationBounds(frames) {
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity], p = [0, 0, 0];
  const N = state.anim ? state.anim.frames : 1;
  const list = frames || [...new Set(Array.from({ length: Math.min(N, 30) }, (_, i) => Math.floor(i * N / Math.min(N, 30))))];
  for (const f of list) {
    for (const it of items(f)) {
      for (const o of it.model.objects) {
        if (o.material.skip || !it.visible(o.short)) continue;
        const n = o.positions.length / 3, step = Math.max(1, Math.floor(n / 400));
        for (let i = 0; i < n; i += step) {
          skinPoint(it.rows, o.joints, o.weights, i, o.positions[i * 3], o.positions[i * 3 + 1], o.positions[i * 3 + 2], p);
          for (let k = 0; k < 3; k++) { if (p[k] < lo[k]) lo[k] = p[k]; if (p[k] > hi[k]) hi[k] = p[k]; }
        }
      }
    }
  }
  return lo[0] === Infinity ? null : [lo, hi];
}

// the bounds' extent in the current view: [left, right, bottom, top] in view units around the target
function viewExtent(bounds, view) {
  let l = Infinity, r = -Infinity, b = Infinity, t = -Infinity;
  const [lo, hi] = bounds;
  for (let i = 0; i < 8; i++) {
    const v = transformPoint(view, i & 1 ? hi[0] : lo[0], i & 2 ? hi[1] : lo[1], i & 4 ? hi[2] : lo[2]);
    l = Math.min(l, v[0]); r = Math.max(r, v[0]); b = Math.min(b, v[1]); t = Math.max(t, v[1]);
  }
  return [l, r, b, t];
}

function fit() {
  if (!state.main) return;
  const bounds = animationBounds();
  if (!bounds) return;
  const [lo, hi] = bounds;
  state.target = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2];
  const [l, r, b, t] = viewExtent(bounds, viewMatrix());
  const canvas = $('gl');
  const aspect = (canvas.clientWidth || 4) / (canvas.clientHeight || 3);
  state.zoom = Math.max((t - b) / 2, (r - l) / 2 / aspect, 1) * 1.15;
  draw();
}

// ------------------------------------------------------------------ the flow and the timeline
// runs of frames that look the same: the animation's own, combined with those of the props shown with it
function computeSegments() {
  const a = state.anim;
  if (!a) { state.segments = []; state.stepped = false; state.distinct = 0; return; }
  const props = state.showProps ? state.props.map(p => p.anim).filter(Boolean) : [];
  if (!props.length) { state.segments = a.segments; state.stepped = a.stepped; state.distinct = a.distinct; return; }
  const all = [a, ...props];
  const ids = new Map(), segments = [];
  for (let f = 0; f < a.frames; f++) {
    const key = all.map(x => {
      const g = Math.min(f, x.frames - 1);
      return x.stepped ? x.segments[x.segmentAt(g)][2] : `f${g}`;
    }).join('|');
    if (!ids.has(key)) ids.set(key, ids.size);
    const id = ids.get(key);
    if (segments.length && segments[segments.length - 1][2] === id) segments[segments.length - 1][1]++;
    else segments.push([f, 1, id]);
  }
  state.segments = segments;
  state.stepped = all.every(x => x.stepped);
  state.distinct = ids.size;
}

function segmentAt(f) {
  const s = state.segments;
  let lo = 0, hi = s.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (s[mid][0] <= f) lo = mid; else hi = mid - 1;
  }
  return lo;
}

function flowLines() {
  const a = state.anim, m = state.meta;
  if (!a) return [];
  const lines = [];
  const secs = (a.frames / FPS).toFixed(2);
  lines.push(`animation ${m.name}:   # ${a.frames} frames (${secs} s), ` +
             (state.stepped ? `stepped: ${state.distinct} distinct picture${state.distinct === 1 ? '' : 's'}, each held`
                        : 'smooth: the pose changes every frame'));
  let previous = null;
  state.segments.forEach(([start, length, sprite], i) => {
    const shown = [...a.visibleAt(start)].filter(([, v]) => v).map(([k]) => k);
    let what;
    if (previous === null) what = shown.length ? shown.join(', ') : 'nothing toggled';
    else {
      const added = shown.filter(s => !previous.includes(s)), removed = previous.filter(s => !shown.includes(s));
      what = [...added.map(s => '+' + s), ...removed.map(s => '-' + s)].join(' ') || 'same meshes';
    }
    previous = shown;
    const range = length === 1 ? `frame ${start + 1}` : `frames ${start + 1}-${start + length}`;
    const head = state.stepped ? `show ${String(sprite).padStart(2, '0')}` : 'pose moves';
    lines.push({ seg: i, text: `    ${head}  hold ${String(length).padStart(3)}   # ${range}   [${what}]` });
  });
  lines.push(`    ${m.loop ? 'repeat' : 'end'}` + (m.cancel_frame ? `   # may be cut short from frame ${m.cancel_frame}` : ''));
  return lines;
}

function renderFlow() {
  const pre = $('flow');
  pre.textContent = '';
  for (const l of flowLines()) {
    const span = document.createElement('span');
    span.textContent = (typeof l === 'string' ? l : l.text) + '\n';
    if (typeof l !== 'string') span.dataset.seg = l.seg;
    pre.append(span);
  }
}

function renderTimeline() {
  const tl = $('timeline');
  tl.querySelectorAll('.seg').forEach(e => e.remove());
  if (!state.anim) return;
  for (const [start, length, sprite] of state.segments) {
    const d = document.createElement('div');
    d.className = 'seg';
    d.style.flex = `${length} 0 0`;
    d.style.background = SHADES[sprite % SHADES.length];
    if (state.stepped) d.textContent = String(sprite).padStart(2, '0');
    d.title = `frames ${start + 1}-${start + length}`;
    tl.insertBefore(d, $('cursor'));
  }
}

function updateReadout() {
  const a = state.anim;
  if (!a) { $('readout').textContent = ''; return; }
  const seg = segmentAt(state.frame);
  $('readout').textContent = `frame ${String(state.frame + 1).padStart(3)} / ${a.frames}`;
  $('cursor').style.left = `${(state.frame + 0.5) / a.frames * 100}%`;
  document.querySelectorAll('#flow span').forEach(s => s.classList.toggle('now', +s.dataset.seg === seg));
}

// ------------------------------------------------------------------ meshes panel
function renderMeshes() {
  const box = $('meshes');
  box.textContent = '';
  if (!state.main) return;
  const vis = state.anim ? state.anim.visibleAt(state.frame) : new Map();
  for (const s of state.main.shorts) {
    const name = document.createElement('span');
    name.textContent = s;
    name.title = s;
    const on = state.overrides.has(s) ? state.overrides.get(s) : (vis.has(s) ? vis.get(s) : true);
    name.className = on ? '' : 'off';
    const sel = document.createElement('select');
    for (const [v, t] of [['', 'auto'], ['1', 'show'], ['0', 'hide']]) sel.add(new Option(t, v));
    sel.value = state.overrides.has(s) ? (state.overrides.get(s) ? '1' : '0') : '';
    sel.onchange = () => {
      if (sel.value === '') state.overrides.delete(s); else state.overrides.set(s, sel.value === '1');
      renderMeshes();
      draw();
    };
    box.append(name, sel);
  }
}

function renderChoices() {
  const box = $('choices');
  box.textContent = '';
  for (const g of activeChoices()) {
    const label = document.createElement('label');
    label.textContent = g.name.replace('#', 'N') + ' ';
    const sel = document.createElement('select');
    for (const m of g.members) sel.add(new Option(m, m));
    sel.add(new Option('all at once', ''));
    sel.value = state.choice.has(g.name) ? state.choice.get(g.name) : g.members[0];
    sel.onchange = () => { state.choice.set(g.name, sel.value); computeSegments(); renderFlow(); draw(); };
    label.append(sel);
    box.append(label);
  }
  box.hidden = !box.childElementCount;
}

// ------------------------------------------------------------------ sounds
let playing = null;

// the current costume's sound banks: [{kind: 'se' | 'vc', list: [{name, file, seconds, ...}]}]
function soundBanks() {
  const s = state.fighter && state.fighter.sounds;
  if (!s) return [];
  const ids = s.costumes[state.costume] || s.costumes[state.fighter.costumes[0]] || {};
  return ['se', 'vc'].filter(k => ids[k] && s.banks[ids[k]]).map(k => ({ kind: k, list: s.banks[ids[k]] }));
}

function soundButton(e) {
  const b = document.createElement('button');
  b.textContent = `▶ ${e.name.replace(/^(se|vc)_[^_]+_/, '')}`;
  b.title = `${e.name} · ${e.seconds.toFixed(2)} s${e.channels > 1 ? ' · stereo' : ''}`;
  b.onclick = () => {
    if (playing) { playing.audio.pause(); playing.button.classList.remove('on'); }
    const audio = new Audio(`${DATA}${state.fighter.name}/${e.file}`);
    playing = { audio, button: b };
    b.classList.add('on');
    audio.onended = () => b.classList.remove('on');
    audio.play();
  };
  return b;
}

function renderSounds() {
  const banks = soundBanks();
  const matched = $('soundMatched'), all = $('soundAll');
  matched.textContent = '';
  all.textContent = '';
  if (!banks.length) {
    $('soundNote').textContent = state.fighter && state.fighter.sounds === undefined
      ? 'No sounds converted for this fighter (convert it again without --no-sounds).' : 'This fighter has no sounds.';
    return;
  }
  const byName = new Map(banks.flatMap(b => b.list.map(e => [e.name, e])));
  const mine = (state.kind === 'body' && state.meta && state.meta.sounds || []).map(n => byName.get(n)).filter(Boolean);
  $('soundNote').textContent = mine.length
    ? 'Named like this animation (a guess from the names: the game\'s scripts decide which sound plays on which frame):'
    : 'No sound is named like this animation. All of the fighter\'s sounds:';
  for (const e of mine) matched.append(soundButton(e));
  const filter = $('soundFilter').value.toLowerCase().trim();
  for (const b of banks) {
    const list = b.list.filter(e => !filter || e.name.toLowerCase().includes(filter));
    if (!list.length) continue;
    const h = document.createElement('h4');
    h.textContent = `${b.kind === 'se' ? 'Sound effects' : 'Voice'} (${list.length})`;
    all.append(h);
    for (const e of list) all.append(soundButton(e));
  }
}

// ------------------------------------------------------------------ selection
// the current model's animations in the current costume
function animations(kind = state.kind) {
  return (state.fighter.animations[kind] || []).filter(a => !a.costumes || a.costumes.includes(state.costume));
}

function renderList() {
  const filter = $('filter').value.toLowerCase().trim();
  const list = $('list');
  list.textContent = '';
  let group = null;
  for (const a of animations()) {
    if (filter && !`${a.name} ${a.title} ${a.group}`.toLowerCase().includes(filter)) continue;
    if (a.group !== group) {
      group = a.group;
      const h = document.createElement('h2');
      h.textContent = group;
      list.append(h);
    }
    const b = document.createElement('button');
    const t = document.createElement('span'), s = document.createElement('small');
    t.textContent = a.title;
    s.textContent = `${a.name} · ${a.frames}f`;
    b.append(t, s);
    b.title = a.name;
    b.dataset.name = a.name;
    b.setAttribute('aria-current', state.meta && state.meta.name === a.name);
    b.onclick = () => selectAnimation(a.name);
    list.append(b);
  }
}

function writeHash() {
  const f = state.fighter;
  if (!f) return;
  history.replaceState(null, '', `#${f.name}/${state.costume}/${state.kind}/${state.meta ? state.meta.name : ''}`);
}

// the model menu: the body and the props, with how many animations each has in this costume
function renderKinds() {
  const ks = $('kind');
  ks.textContent = '';
  for (const k of Object.keys(state.fighter.models)) {
    const n = animations(k).length;
    ks.add(new Option(`${k}${n ? ` (${n})` : ''}`, k));
  }
  ks.value = state.kind;
}

async function selectFighter(name, costume, kind, anim) {
  const token = ++state.token;
  message('Loading…');
  const fighter = await fetchJSON(`${DATA}${name}/fighter.json`);
  if (token !== state.token) return;
  state.fighter = fighter;
  state.costume = fighter.costumes.includes(costume) ? costume : fighter.costumes[0];
  $('fighter').value = name;
  const cs = $('costume');
  cs.textContent = '';
  for (const c of fighter.costumes) cs.add(new Option(c, c));
  cs.value = state.costume;
  state.kind = fighter.models[kind] ? kind : 'body';
  renderKinds();
  state.overrides.clear();
  await selectModel(anim);
}

async function selectModel(anim) {
  const token = ++state.token;
  message('Loading model…');
  const path = modelPath(state.kind);
  const model = await gpuModel(path);
  if (token !== state.token) return;
  state.main = model;
  if (state.kind === 'body') setMode(defaultMode(model), false);
  if (renderer.missingFormats.size) {
    message(`This browser cannot show ${[...renderer.missingFormats].join(', ')} textures; those parts are drawn plain.`);
  } else message('');
  renderList();
  const list = animations();
  const wanted = list.find(a => a.name === anim) || list.find(a => /wait1$/.test(a.name)) || list[0];
  if (wanted) await selectAnimation(wanted.name, true);
  else { state.meta = null; state.anim = null; renderFlow(); renderTimeline(); renderMeshes(); fit(); }
}

async function selectAnimation(name, refit = true) {
  const token = ++state.token;
  const meta = animations().find(a => a.name === name);
  if (!meta) return;
  const anim = await loadAnimation(meta);
  // props that play an animation of the same name with this one
  const props = [];
  if (state.kind === 'body') {
    for (const kind of meta.props || []) {
      const list = animations(kind);
      const other = list.find(a => a.name === meta.name) || list.find(a => a.name === meta.name.slice(0, -1));
      const path = modelPath(kind);
      if (!other || !path) continue;
      props.push({ model: await gpuModel(path), anim: await loadAnimation(other), kind });
    }
  }
  if (token !== state.token) return;
  state.meta = meta;
  state.anim = anim;
  state.props = props;
  state.frame = 0;
  // the game shows some animations from the front (results screens): start there; orbit from it as you like
  const wantFront = meta.camera === 'front';
  if (wantFront !== state.front) {
    state.front = wantFront;
    state.yaw = wantFront ? -Math.PI / 2 : 0;
    state.pitch = 0;
  }
  computeSegments();
  renderChoices();
  document.querySelectorAll('#list button').forEach(b => b.setAttribute('aria-current', b.dataset.name === name));
  $('title').textContent = meta.title;
  $('file').textContent = animationFile(meta);
  const facts = [`${anim.frames} frames (${(anim.frames / FPS).toFixed(2)} s)`,
                 state.stepped ? `stepped, ${state.distinct} distinct picture${state.distinct === 1 ? '' : 's'}` : 'smooth'];
  if (meta.loop) facts.push('loops');
  if (meta.cancel_frame) facts.push(`can be cut short from frame ${meta.cancel_frame}`);
  if (meta.move) facts.push('moves the fighter');
  if (props.length) facts.push(`with ${props.map(p => p.kind).join(', ')}`);
  if (meta.camera === 'front') facts.push('shown from the front in the game');
  $('facts').textContent = `${state.fighter.display} · ${facts.join(' · ')}`;
  renderFlow();
  renderTimeline();
  renderMeshes();
  renderSounds();
  writeHash();
  if (refit) fit(); else draw();
}

function setFrame(f) {
  const n = state.anim ? state.anim.frames : 1;
  state.frame = ((f % n) + n) % n;
  draw();
  if (!state.playing) renderMeshes();
}

function stepSegment(d) {
  const a = state.anim;
  if (!a) return;
  const n = state.segments.length;
  const i = ((segmentAt(state.frame) + d) % n + n) % n;
  setFrame(state.segments[i][0]);
}

function setMode(mode, remember = true) {
  state.mode = mode;
  if (remember && state.fighter) localStorage.setItem(`udv-mode-${state.fighter.name}`, mode);
  $('mode2d').setAttribute('aria-pressed', mode === '2d');
  $('mode3d').setAttribute('aria-pressed', mode === '3d');
  $('lit').disabled = mode === '2d';
  if (mode === '2d') { state.pitch = 0; state.yaw = state.meta && state.meta.camera === 'front' ? -Math.PI / 2 : 0; }
  fit();
}

function defaultMode(model) {
  const saved = localStorage.getItem(`udv-mode-${state.fighter.name}`);
  if (saved === '2d' || saved === '3d') return saved;
  const mats = Object.values(model.materials);
  const flatLook = mats.length && mats.every(m => !m.tex.col) && mats.some(m => m.tex.emi);
  return flatLook ? '2d' : '3d';
}

function setPlaying(p) {
  state.playing = p;
  $('play').textContent = p ? 'Pause' : 'Play';
  if (!p) renderMeshes();
}

// ------------------------------------------------------------------ export
async function exportZip() {
  const a = state.anim, m = state.meta;
  if (!a) return;
  const status = $('exportStatus');
  const pxPerUnit = +$('scale').value;
  const segments = state.stepped ? state.segments : Array.from({ length: a.frames }, (_, f) => [f, 1, f]);
  const view = viewMatrix();
  const bounds = animationBounds(segments.map(s => s[0]));
  if (!bounds) return;
  let [l, r, b, t] = viewExtent(bounds, view);
  const marginX = (r - l) * 0.08 + 1, marginY = (t - b) * 0.08 + 1;
  l -= marginX; r += marginX; b -= marginY; t += marginY;
  let scale = pxPerUnit;
  const max = 4096;
  if ((r - l) * scale > max || (t - b) * scale > max) scale = Math.floor(Math.min(max / (r - l), max / (t - b)));
  const W = Math.ceil((r - l) * scale), H = Math.ceil((t - b) * scale);
  const proj = ortho(l, l + W / scale, t - H / scale, t, 1, 600);
  const origin = transformPoint(view, 0, 0, 0);
  const job = {
    name: m.name, frames: a.frames, segments, size: [W, H], pxPerUnit: scale,
    origin: [(origin[0] - l) * scale, (t - origin[1]) * scale],
    render: frame => renderer.renderPixels(items(frame), view, proj, W, H, { lit: state.lit, flat: state.mode === '2d' }),
    flow: flowLines().map(x => (typeof x === 'string' ? x : x.text)).join('\n') + '\n',
    progress: (done, all) => { status.textContent = `Rendering ${done} / ${all}…`; },
  };
  $('exportZip').disabled = true;
  try {
    const zip = await exportSprites(job);
    const link = document.createElement('a');
    link.href = URL.createObjectURL(zip);
    link.download = `${state.fighter.name}-${state.costume}-${m.name}.zip`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    status.textContent = `Saved ${link.download} (${(zip.size / 1e6).toFixed(1)} MB).`;
  } catch (e) {
    status.textContent = `Export failed: ${e.message}`;
  } finally {
    $('exportZip').disabled = false;
    draw();
  }
}

function savePng() {
  if (!state.anim) return;
  draw();
  $('gl').toBlob(blob => {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `${state.fighter.name}-${state.costume}-${state.meta.name}-${state.frame + 1}.png`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  }, 'image/png');
}

// ------------------------------------------------------------------ input
function bind() {
  $('fighter').onchange = e => selectFighter(e.target.value, state.costume, 'body', state.meta?.name);
  $('costume').onchange = e => { state.costume = e.target.value; renderKinds(); selectModel(state.meta?.name); };
  $('kind').onchange = e => { state.kind = e.target.value; state.overrides.clear(); selectModel(); };
  $('filter').oninput = renderList;
  $('soundFilter').oninput = renderSounds;
  $('play').onclick = () => setPlaying(!state.playing);
  $('prev').onclick = () => { setPlaying(false); setFrame(state.frame - 1); };
  $('next').onclick = () => { setPlaying(false); setFrame(state.frame + 1); };
  $('prevS').onclick = () => { setPlaying(false); stepSegment(-1); };
  $('nextS').onclick = () => { setPlaying(false); stepSegment(1); };
  $('speed').onchange = e => { state.speed = +e.target.value; };
  $('root').onchange = e => { state.rootMotion = e.target.checked; fit(); };
  $('props').onchange = e => { state.showProps = e.target.checked; computeSegments(); renderFlow(); renderTimeline(); fit(); };
  $('lit').onchange = e => { state.lit = e.target.checked; draw(); };
  $('bones').onchange = e => { state.bones = e.target.checked; draw(); };
  $('bg').onchange = e => { $('stage').className = e.target.value; };
  $('mode2d').onclick = () => setMode('2d');
  $('mode3d').onclick = () => setMode('3d');
  $('viewSide').onclick = () => { state.yaw = 0; state.pitch = 0; fit(); };
  $('viewFront').onclick = () => { state.yaw = -Math.PI / 2; state.pitch = 0; fit(); };
  $('viewFit').onclick = fit;
  $('exportZip').onclick = exportZip;
  $('savePng').onclick = savePng;
  $('timeline').onclick = e => {
    if (!state.anim) return;
    const r = $('timeline').getBoundingClientRect();
    setPlaying(false);
    setFrame(Math.floor((e.clientX - r.left) / r.width * state.anim.frames));
  };
  const stage = $('stage');
  let drag = null;
  stage.onpointerdown = e => { drag = { x: e.clientX, y: e.clientY, pan: e.shiftKey || e.button === 1 }; stage.setPointerCapture(e.pointerId); };
  stage.onpointermove = e => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    drag.x = e.clientX; drag.y = e.clientY;
    if (drag.pan || state.mode === '2d') {
      const k = 2 * state.zoom / stage.clientHeight, v = viewMatrix();
      for (let i = 0; i < 3; i++) state.target[i] += -dx * k * v[i * 4] + dy * k * v[i * 4 + 1];
    } else {
      state.yaw += dx * 0.01;
      state.pitch = Math.max(-1.5, Math.min(1.5, state.pitch + dy * 0.01));
    }
    draw();
  };
  stage.onpointerup = () => { drag = null; };
  stage.onwheel = e => { e.preventDefault(); state.zoom *= Math.exp(e.deltaY * 0.001); draw(); };
  addEventListener('resize', draw);
  addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT' && e.target.type === 'search') return;
    if (e.key === ' ') { e.preventDefault(); setPlaying(!state.playing); }
    else if (e.key === 'ArrowLeft') { setPlaying(false); setFrame(state.frame - 1); }
    else if (e.key === 'ArrowRight') { setPlaying(false); setFrame(state.frame + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setPlaying(false); stepSegment(-1); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); setPlaying(false); stepSegment(1); }
  });
  let last = performance.now(), acc = 0;
  const tick = now => {
    const dt = Math.min(0.25, (now - last) / 1000);
    last = now;
    if (state.playing && state.anim) {
      acc += dt * FPS * state.speed;
      const n = Math.floor(acc);
      if (n > 0) { acc -= n; setFrame(state.frame + n); }
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

async function start() {
  try {
    renderer = new Renderer($('gl'));
  } catch (e) {
    message(e.message);
    return;
  }
  bind();
  try {
    state.index = await fetchJSON(`${DATA}index.json`);
  } catch (e) {
    message('No converted fighters found. Run `python -m udv convert <fighter>` and reload.');
    return;
  }
  const fs = $('fighter');
  for (const f of state.index.fighters) fs.add(new Option(f.display, f.name));
  addEventListener('hashchange', route);
  await route();
}

// #fighter/costume/model/animation
async function route() {
  const [name, costume, kind, anim] = decodeURIComponent(location.hash.slice(1)).split('/');
  const known = state.index.fighters.find(f => f.name === name) || state.index.fighters[0];
  if (!known) return;
  if (state.fighter && state.fighter.name === known.name && (costume || state.costume) === state.costume &&
      (kind || 'body') === state.kind) {
    if (anim && anim !== state.meta?.name) await selectAnimation(anim);
    return;
  }
  await selectFighter(known.name, costume, kind || 'body', anim);
}

window.udv = { state, selectFighter, selectModel, selectAnimation, animations, draw, items, animationBounds,
               viewMatrix, renderer: () => renderer };

start();
