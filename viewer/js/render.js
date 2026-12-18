// SPDX-License-Identifier: GPL-3.0-or-later
// WebGL2 drawing of converted models: GPU skinning from a bone texture, the materials' textures and colour values,
// draw order and depth/blend/cull state as the files give them, and offscreen rendering for exports.
import { typed } from './data.js';
import { Skeleton } from './pose.js';

const VS = `#version 300 es
layout(location=0) in vec3 aPos;
layout(location=1) in vec3 aNormal;
layout(location=2) in vec2 aUv0;
layout(location=3) in uvec4 aJoints;
layout(location=4) in vec4 aWeights;
layout(location=5) in vec2 aUv1;
uniform highp sampler2D uBones;
uniform mat4 uView, uProj;
out vec3 vNormal;
out vec2 vUv0, vUv1;
mat4 bone(uint i) {
  int y = int(i);
  return transpose(mat4(texelFetch(uBones, ivec2(0, y), 0), texelFetch(uBones, ivec2(1, y), 0),
                        texelFetch(uBones, ivec2(2, y), 0), vec4(0.0, 0.0, 0.0, 1.0)));
}
void main() {
  mat4 skin = aWeights.x * bone(aJoints.x) + aWeights.y * bone(aJoints.y)
            + aWeights.z * bone(aJoints.z) + aWeights.w * bone(aJoints.w);
  vec4 world = skin * vec4(aPos, 1.0);
  vNormal = mat3(uView) * (mat3(skin) * aNormal);
  vUv0 = aUv0;
  vUv1 = aUv1;
  gl_Position = uProj * uView * world;
}`;

const FS = `#version 300 es
precision highp float;
in vec3 vNormal;
in vec2 vUv0, vUv1;
uniform sampler2D uCol, uCol2, uEmi, uEmi2, uPrm;
uniform int uHas;                 // 1 col, 2 col2, 4 emi, 8 emi2, 16 prm
uniform vec4 uCV3, uCV6, uCV8, uCV13, uCV31, uTex0;
uniform vec3 uAlpha;              // x: the least alpha a texel counts as (CustomVector0.x), y: 1 = alpha test,
                                  // z: 1 = drawn solid (no blending)
uniform float uLit;
uniform vec4 uFlat;               // 2-D: one colour per material (rgb, sRGB), when a is 1
out vec4 outColor;
vec2 layer(vec2 uv, vec4 t) { return uv * t.xy + t.zw; }
vec3 srgb(vec3 c) {               // linear -> sRGB, exactly (textures marked sRGB are decoded by the same curve)
  c = clamp(c, 0.0, 1.0);
  return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}
void main() {
  if (uFlat.a > 0.5) {
    outColor = vec4(uFlat.rgb, 1.0);
    return;
  }
  vec2 uv = layer(vUv0, uCV6);
  vec4 base = (uHas & 1) != 0 ? texture(uCol, layer(uv, uTex0)) : vec4(0.0, 0.0, 0.0, 1.0);
  if ((uHas & 2) != 0) {
    vec4 c2 = texture(uCol2, layer(vUv1, uCV31));
    base.rgb = mix(base.rgb, c2.rgb, c2.a);
  }
  if ((uHas & 5) == 0) base = vec4(0.55, 0.55, 0.55, 1.0);
  // alpha as the game's shaders take it: the colour texture's times the emission texture's, raised to at least
  // CustomVector0.x (so 1 there means the textures' alpha is not used); the alpha test drops texels below a half
  float alpha = base.a;
  if ((uHas & 4) != 0) alpha *= texture(uEmi, uv).a;
  alpha = max(alpha, uAlpha.x);
  if (uAlpha.y > 0.5 && alpha < 0.5) discard;
  vec3 albedo = base.rgb * uCV13.rgb;
  vec4 prm = (uHas & 16) != 0 ? texture(uPrm, uv) : vec4(0.0, 0.6, 1.0, 0.0);
  vec3 n = normalize(gl_FrontFacing ? vNormal : -vNormal);
  vec3 key = normalize(vec3(-0.45, 0.65, 0.62));
  vec3 fill = normalize(vec3(0.6, -0.1, 0.8));
  float diffuse = max(dot(n, key), 0.0) * 0.85 + max(dot(n, fill), 0.0) * 0.25;
  vec3 color = albedo * (0.32 * prm.b + diffuse) * (1.0 - 0.6 * prm.r);
  if ((uHas & 16) != 0) {
    vec3 h = normalize(key + vec3(0.0, 0.0, 1.0));
    float shine = mix(80.0, 6.0, prm.g);
    color += mix(vec3(0.04), albedo, prm.r) * pow(max(dot(n, h), 0.0), shine) * (1.0 - prm.g) * 1.5;
  }
  color = mix(albedo, color, uLit);
  if ((uHas & 4) != 0) color += texture(uEmi, uv).rgb * uCV3.rgb;
  if ((uHas & 8) != 0) color += texture(uEmi2, vUv1).rgb * uCV3.rgb;
  color *= uCV8.rgb;
  // what is drawn solid (without blending) is opaque, whatever its alpha: it covers what is behind it
  float a = uAlpha.z > 0.5 ? 1.0 : clamp(alpha, 0.0, 1.0);
  outColor = vec4(srgb(color) * a, a);
}`;

const PASSES = { opaque: 0, far: 1, sort: 2, near: 3 };
const SLOTS = { Texture0: 'col', Texture1: 'col2', Texture5: 'emi', Texture14: 'emi2', Texture6: 'prm' };
const ONE = [1, 1, 1, 1], IDENTITY_UV = [1, 1, 0, 0];

function compile(gl, type, src) {
  const s = gl.createShader(type);
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
  return s;
}

export class Renderer {
  constructor(canvas) {
    const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: true,
                                             preserveDrawingBuffer: true });
    if (!gl) throw new Error('This browser has no WebGL 2.');
    this.gl = gl;
    this.canvas = canvas;
    this.ext = {
      s3tc: gl.getExtension('WEBGL_compressed_texture_s3tc'),
      s3tcSrgb: gl.getExtension('WEBGL_compressed_texture_s3tc_srgb'),
      rgtc: gl.getExtension('EXT_texture_compression_rgtc'),
      bptc: gl.getExtension('EXT_texture_compression_bptc'),
    };
    this.missingFormats = new Set();
    const p = gl.createProgram();
    gl.attachShader(p, compile(gl, gl.VERTEX_SHADER, VS));
    gl.attachShader(p, compile(gl, gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    this.program = p;
    this.u = {};
    for (const name of ['uBones', 'uView', 'uProj', 'uCol', 'uCol2', 'uEmi', 'uEmi2', 'uPrm', 'uHas', 'uAlpha', 'uCV3',
                        'uCV6', 'uCV8', 'uCV13', 'uCV31', 'uTex0', 'uLit', 'uFlat']) {
      this.u[name] = gl.getUniformLocation(p, name);
    }
    this.textures = new Map();
    this.white = this.solidTexture([255, 255, 255, 255]);
  }

  // a material's one colour for 2-D: the average of its colour texture (else its emission texture), weighted by
  // alpha, averaged in sRGB as the flat sprites are, read back from the GPU (which decodes every texture format);
  // plain grey without either
  flatColor(m) {
    if (m.flat) return m.flat;
    const t = m.tex.col || m.tex.emi;
    if (!t) return (m.flat = [140 / 255, 140 / 255, 140 / 255]);
    const gl = this.gl;
    // (saved before anything is bound here, and put back whatever happens: drawing must go on where it was going)
    const previous = gl.getParameter(gl.FRAMEBUFFER_BINDING);
    try {
      return this.measureFlat(m, t);
    } finally {
      gl.bindFramebuffer(gl.FRAMEBUFFER, previous);
      gl.bindVertexArray(null);
    }
  }

  measureFlat(m, t) {
    const gl = this.gl;
    if (!this.avg) {
      const vs = `#version 300 es
out vec2 vUv;
void main() { vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)); vUv = p; gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }`;
      const fs = `#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uTex;
out vec4 o;
vec3 srgb(vec3 c) {
  c = clamp(c, 0.0, 1.0);
  return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}
void main() { vec4 t = texture(uTex, vUv); o = vec4(srgb(t.rgb), t.a); }`;
      const prog = gl.createProgram();
      gl.attachShader(prog, compile(gl, gl.VERTEX_SHADER, vs));
      gl.attachShader(prog, compile(gl, gl.FRAGMENT_SHADER, fs));
      gl.linkProgram(prog);
      const target = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, target);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 16, 16, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      const fb = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, target, 0);
      this.avg = { prog, fb, vao: gl.createVertexArray(), loc: gl.getUniformLocation(prog, 'uTex') };
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.avg.fb);
    gl.viewport(0, 0, 16, 16);
    gl.disable(gl.BLEND); gl.disable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE);
    gl.useProgram(this.avg.prog);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.uniform1i(this.avg.loc, 0);
    gl.bindVertexArray(this.avg.vao);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    const px = new Uint8Array(16 * 16 * 4);
    gl.readPixels(0, 0, 16, 16, gl.RGBA, gl.UNSIGNED_BYTE, px);
    let r = 0, g = 0, b = 0, w = 0, r0 = 0, g0 = 0, b0 = 0;
    for (let i = 0; i < px.length; i += 4) {
      const a = px[i + 3] / 255;
      r += px[i] * a; g += px[i + 1] * a; b += px[i + 2] * a; w += a;
      r0 += px[i]; g0 += px[i + 1]; b0 += px[i + 2];
    }
    m.flat = w > 0.5 ? [r / w / 255, g / w / 255, b / w / 255] : [r0 / 256 / 255, g0 / 256 / 255, b0 / 256 / 255];
    return m.flat;
  }

  solidTexture(rgba) {
    const gl = this.gl;
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(rgba));
    return t;
  }

  texture(id, c) {
    if (this.textures.has(id)) return this.textures.get(id);
    const gl = this.gl, h = c.header, data = typed(c, h.data, Uint8Array), e = this.ext;
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    const compressed = {
      bc1: h.srgb ? e.s3tcSrgb?.COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT : e.s3tc?.COMPRESSED_RGBA_S3TC_DXT1_EXT,
      bc2: h.srgb ? e.s3tcSrgb?.COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT : e.s3tc?.COMPRESSED_RGBA_S3TC_DXT3_EXT,
      bc3: h.srgb ? e.s3tcSrgb?.COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT : e.s3tc?.COMPRESSED_RGBA_S3TC_DXT5_EXT,
      bc4: e.rgtc?.COMPRESSED_RED_RGTC1_EXT, bc4s: e.rgtc?.COMPRESSED_SIGNED_RED_RGTC1_EXT,
      bc5: e.rgtc?.COMPRESSED_RED_GREEN_RGTC2_EXT, bc5s: e.rgtc?.COMPRESSED_SIGNED_RED_GREEN_RGTC2_EXT,
      bc6u: e.bptc?.COMPRESSED_RGB_BPTC_UNSIGNED_FLOAT_EXT, bc6s: e.bptc?.COMPRESSED_RGB_BPTC_SIGNED_FLOAT_EXT,
      bc7: h.srgb ? e.bptc?.COMPRESSED_SRGB_ALPHA_BPTC_UNORM_EXT : e.bptc?.COMPRESSED_RGBA_BPTC_UNORM_EXT,
    };
    let ok = true;
    try {
      if (h.kind === 'rgba8') {
        gl.texImage2D(gl.TEXTURE_2D, 0, h.srgb ? gl.SRGB8_ALPHA8 : gl.RGBA8, h.width, h.height, 0, gl.RGBA,
                      gl.UNSIGNED_BYTE, data);
      } else if (h.kind === 'r8') {
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, h.width, h.height, 0, gl.RED, gl.UNSIGNED_BYTE, data);
      } else if (compressed[h.kind]) {
        gl.compressedTexImage2D(gl.TEXTURE_2D, 0, compressed[h.kind], h.width, h.height, 0, data);
      } else {
        ok = false;
      }
      if (gl.getError() !== gl.NO_ERROR) ok = false;
    } catch (err) {
      ok = false;
    }
    if (!ok) {
      this.missingFormats.add(h.kind);
      gl.deleteTexture(t);
      this.textures.set(id, null);
      return null;
    }
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT);
    this.textures.set(id, t);
    return t;
  }

  // a converted model (container) and its textures ({id: container}) -> what draw() takes
  model(c, textureContainers) {
    const gl = this.gl, h = c.header;
    const skeleton = new Skeleton(h.skeleton);
    const materials = {};
    for (const [label, m] of Object.entries(h.materials)) {
      const tex = {};
      for (const [slot, id] of Object.entries(m.textures)) {
        if (SLOTS[slot] && textureContainers[id]) tex[SLOTS[slot]] = this.texture(id, textureContainers[id]);
      }
      const b = m.blend || { src: 1, dst: 0 };
      const pass = PASSES[(/_(opaque|far|sort|near)$/.exec(m.shader || '') || [])[1]] ?? 0;
      materials[label] = {
        label, tex, pass, params: m.params, cull: m.rasterizer ? m.rasterizer.cull : 0,
        skip: b.src === 0 && b.dst === 1,
        blend: b.src === 1 && b.dst === 0 ? null : (b.dst === 1 ? 'add' : 'alpha'),
      };
    }
    const objects = h.objects.map((o, order) => {
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      const attrib = (loc, ref, Type, size, integer) => {
        const buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, typed(c, ref, Type), gl.STATIC_DRAW);
        gl.enableVertexAttribArray(loc);
        if (integer) gl.vertexAttribIPointer(loc, size, gl.UNSIGNED_SHORT, 0, 0);
        else gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
      };
      attrib(0, o.position, Float32Array, 3);
      if (o.normal) attrib(1, o.normal, Float32Array, 3); else gl.vertexAttrib3f(1, 0, 1, 0);
      if (o.uv0) attrib(2, o.uv0, Float32Array, 2); else gl.vertexAttrib2f(2, 0, 0);
      attrib(3, o.joints, Uint16Array, 4, true);
      attrib(4, o.weights, Float32Array, 4);
      if (o.uv1) attrib(5, o.uv1, Float32Array, 2); else gl.vertexAttrib2f(5, 0, 0);
      const ib = gl.createBuffer();
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
      const u32 = o.index_type === 'u32';
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, typed(c, o.index, u32 ? Uint32Array : Uint16Array), gl.STATIC_DRAW);
      gl.bindVertexArray(null);
      const material = materials[o.material];
      return { vao, count: o.indices, type: u32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT, material, short: o.short,
               subindex: o.subindex,
               name: o.name, order, sortBias: o.sort_bias, depthWrite: o.depth_write, depthTest: o.depth_test,
               positions: typed(c, o.position, Float32Array), joints: typed(c, o.joints, Uint16Array),
               weights: typed(c, o.weights, Float32Array) };
    });
    objects.sort((a, b) => (a.material.pass - b.material.pass) || (a.sortBias - b.sortBias) || (a.order - b.order));
    const boneTex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, boneTex);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, 3, skeleton.names.length + 1, 0, gl.RGBA, gl.FLOAT, null);
    const shorts = [...new Set(h.objects.map(o => o.short))];
    return { skeleton, objects, materials, boneTex, shorts };
  }

  setBones(model, rows) {
    const gl = this.gl;
    gl.bindTexture(gl.TEXTURE_2D, model.boneTex);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 3, model.skeleton.names.length + 1, gl.RGBA, gl.FLOAT, rows);
  }

  // draw several posed models: [{model, rows, visible(short) -> bool, material(label, param) -> values}]
  // flat: 2-D, as the flat sprites are drawn: one colour per material, no lighting, layers painted in order
  // (all outer outlines, then inner outlines, then bodies: the meshes' subindex), no depth test
  draw(items, view, proj, { width, height, lit = true, clear = true, flat = false } = {}) {
    const gl = this.gl;
    if (flat) {                                   // (the colours first: working them out uses the GPU too)
      for (const item of items) for (const o of item.model.objects) if (!o.material.flat) this.flatColor(o.material);
    }
    gl.viewport(0, 0, width, height);
    if (clear) {
      gl.clearColor(0, 0, 0, 0);
      gl.clearDepth(1);
      gl.depthMask(true);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    }
    gl.useProgram(this.program);
    gl.uniformMatrix4fv(this.u.uView, false, view);
    gl.uniformMatrix4fv(this.u.uProj, false, proj);
    gl.uniform1f(this.u.uLit, lit ? 1 : 0);
    gl.uniform1i(this.u.uBones, 5);
    gl.frontFace(gl.CCW);
    const units = { col: [0, 'uCol', 1], col2: [1, 'uCol2', 2], emi: [2, 'uEmi', 4], emi2: [3, 'uEmi2', 8],
                    prm: [4, 'uPrm', 16] };
    for (const [, [unit, name]] of Object.entries(units)) gl.uniform1i(this.u[name], unit);
    const queue = [];
    for (const item of items) {
      for (const o of item.model.objects) {
        if (!o.material.skip && item.visible(o.short)) queue.push([item, o]);
      }
    }
    if (flat) {
      queue.sort((a, b) => (a[1].subindex - b[1].subindex) || (a[1].material.pass - b[1].material.pass)
                           || (a[1].sortBias - b[1].sortBias) || (items.indexOf(a[0]) - items.indexOf(b[0])));
    } else {
      queue.sort((a, b) => (a[1].material.pass - b[1].material.pass));
    }
    let boundModel = null;
    for (const [item, o] of queue) {
      if (boundModel !== item.model) {
        this.setBones(item.model, item.rows);
        gl.activeTexture(gl.TEXTURE5);
        gl.bindTexture(gl.TEXTURE_2D, item.model.boneTex);
        boundModel = item.model;
      }
      const m = o.material;
      let has = 0;
      for (const [slot, [unit, , bit]] of Object.entries(units)) {
        gl.activeTexture(gl.TEXTURE0 + unit);
        const t = m.tex[slot];
        gl.bindTexture(gl.TEXTURE_2D, t || this.white);
        if (t) has |= bit;
      }
      gl.uniform1i(this.u.uHas, has);
      const vec = name => item.material(m.label, name) || m.params[name];
      // alpha (see the shader). The game alpha-tests per shader program; here solid materials that have
      // CustomVector0 are tested: for a solid material the textures' alpha matters only through the test
      const cv0 = vec('CustomVector0');
      gl.uniform3f(this.u.uAlpha, cv0 ? cv0[0] : 0, cv0 && !m.blend ? 1 : 0, m.blend ? 0 : 1);
      gl.uniform4fv(this.u.uCV3, vec('CustomVector3') || ONE);
      gl.uniform4fv(this.u.uCV6, vec('CustomVector6') || IDENTITY_UV);
      gl.uniform4fv(this.u.uCV8, vec('CustomVector8') || ONE);
      gl.uniform4fv(this.u.uCV13, vec('CustomVector13') || ONE);
      gl.uniform4fv(this.u.uCV31, vec('CustomVector31') || IDENTITY_UV);
      const t0 = item.material(m.label, 'nfTexture0[0]');
      gl.uniform4fv(this.u.uTex0, t0 ? [t0[0], t0[1], t0[3], t0[4]] : IDENTITY_UV);
      if (flat) {
        const c = m.flat;
        gl.uniform4f(this.u.uFlat, c[0], c[1], c[2], 1);
        gl.disable(gl.DEPTH_TEST);
        gl.depthMask(false);
        gl.disable(gl.CULL_FACE);
        gl.disable(gl.BLEND);
        gl.bindVertexArray(o.vao);
        gl.drawElements(gl.TRIANGLES, o.count, o.type, 0);
        continue;
      }
      gl.uniform4f(this.u.uFlat, 0, 0, 0, 0);
      if (o.depthTest) gl.enable(gl.DEPTH_TEST); else gl.disable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      gl.depthMask(!!o.depthWrite);
      if (m.cull === 2) gl.disable(gl.CULL_FACE);
      else { gl.enable(gl.CULL_FACE); gl.cullFace(m.cull === 1 ? gl.FRONT : gl.BACK); }
      if (m.blend) {
        gl.enable(gl.BLEND);
        if (m.blend === 'add') gl.blendFunc(gl.ONE, gl.ONE);
        else gl.blendFuncSeparate(gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      } else {
        gl.disable(gl.BLEND);
      }
      gl.bindVertexArray(o.vao);
      gl.drawElements(gl.TRIANGLES, o.count, o.type, 0);
    }
    gl.bindVertexArray(null);
    gl.depthMask(true);
  }

  // draw on the page's canvas (whatever framebuffer was left bound)
  drawCanvas(items, view, proj, opts) {
    this.gl.bindFramebuffer(this.gl.FRAMEBUFFER, null);
    this.draw(items, view, proj, opts);
  }

  // render offscreen at a given size (multisampled) and read back straight-alpha RGBA rows, top row first
  renderPixels(items, view, proj, width, height, opts = {}) {
    const gl = this.gl;
    const samples = Math.min(4, gl.getParameter(gl.MAX_SAMPLES));
    const msFb = gl.createFramebuffer(), color = gl.createRenderbuffer(), depth = gl.createRenderbuffer();
    gl.bindRenderbuffer(gl.RENDERBUFFER, color);
    gl.renderbufferStorageMultisample(gl.RENDERBUFFER, samples, gl.RGBA8, width, height);
    gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
    gl.renderbufferStorageMultisample(gl.RENDERBUFFER, samples, gl.DEPTH_COMPONENT24, width, height);
    gl.bindFramebuffer(gl.FRAMEBUFFER, msFb);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, color);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
    this.draw(items, view, proj, { width, height, ...opts });
    const outFb = gl.createFramebuffer(), outRb = gl.createRenderbuffer();
    gl.bindRenderbuffer(gl.RENDERBUFFER, outRb);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, width, height);
    gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, outFb);
    gl.framebufferRenderbuffer(gl.DRAW_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, outRb);
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER, msFb);
    gl.blitFramebuffer(0, 0, width, height, 0, 0, width, height, gl.COLOR_BUFFER_BIT, gl.NEAREST);
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER, outFb);
    const raw = new Uint8Array(width * height * 4);
    gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, raw);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    for (const x of [msFb, outFb]) gl.deleteFramebuffer(x);
    for (const x of [color, depth, outRb]) gl.deleteRenderbuffer(x);
    // flip to top-first rows and undo the premultiplied alpha
    const out = new Uint8ClampedArray(width * height * 4);
    for (let y = 0; y < height; y++) {
      const src = (height - 1 - y) * width * 4, dst = y * width * 4;
      for (let x = 0; x < width * 4; x += 4) {
        const a = raw[src + x + 3];
        if (a === 0) continue;
        const k = 255 / a;
        out[dst + x] = raw[src + x] * k; out[dst + x + 1] = raw[src + x + 1] * k;
        out[dst + x + 2] = raw[src + x + 2] * k; out[dst + x + 3] = a;
      }
    }
    return out;
  }
}
