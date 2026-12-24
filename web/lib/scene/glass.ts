// Draws the boxes of /car with WebGL2, over the points of the scene: glass faces, and lines that
// keep their width on the screen. What to draw comes from garage.ts.

import type { Picture } from "../car";
import { type Drawn, type Extent, toScene } from "./garage";
import { link } from "./gl";
import { type Frame, FOV, type Look, type Rgb } from "./renderer";

const PLACE = `
uniform mat4 uView;
uniform vec4 uProj;
uniform vec3 uLow, uSize, uIntoLow, uIntoSize;
uniform float uStretch;
// a shape on its way to another one fills more and more of that one's place
vec3 place(vec3 p) {
  vec3 share = (p - uLow) / max(uSize, vec3(1e-5));
  return mix(p, uIntoLow + share * uIntoSize, uStretch);
}
vec4 toClip(vec3 p) {
  vec4 eye = uView * vec4(p, 1.0);
  float depth = max(0.2, -eye.z);
  return vec4(eye.x * uProj.x + uProj.z * depth, eye.y * uProj.y + uProj.w * depth, depth * 0.01, depth);
}`;

const LINE_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 aFrom;
layout(location=1) in vec3 aTo;
layout(location=2) in vec2 aPart; // where on its path this piece begins and ends, 0..1
${PLACE}
uniform vec2 uScreen;
uniform float uWidth, uReveal;
out float vSide;
out float vHalf;
void main() {
  // a corner of the quad: which end, which side
  float end = float(gl_VertexID & 1), side = float(gl_VertexID >> 1) * 2.0 - 1.0;
  float shown = clamp((uReveal - aPart.x) / max(aPart.y - aPart.x, 1e-5), 0.0, 1.0);
  vec4 a = toClip(place(aFrom)), b = toClip(place(mix(aFrom, aTo, shown)));
  vec2 along = (b.xy / b.w - a.xy / a.w) * uScreen;
  float size = length(along);
  vec2 across = size > 1e-4 ? vec2(-along.y, along.x) / size : vec2(0.0);
  vec4 at = mix(a, b, end);
  vHalf = uWidth * 0.5 + 1.0; // a pixel more, for the soft edge
  vSide = side * vHalf;
  at.xy += across * side * vHalf / uScreen * at.w;
  gl_Position = shown > 0.0 ? at : vec4(2.0, 2.0, 2.0, 1.0);
}`;

const LINE_FRAGMENT = `#version 300 es
precision mediump float;
in float vSide;
in float vHalf;
uniform vec3 uColor;
uniform float uAlpha, uGlow;
out vec4 color;
void main() {
  float a = uAlpha * smoothstep(vHalf, vHalf - 1.5, abs(vSide));
  color = vec4(uColor * a, a * mix(1.0, 0.45, uGlow)); // premultiplied; glow adds up
}`;

const FACE_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 aAt;
layout(location=1) in vec3 aNormal;
${PLACE}
out float vEdge;
void main() {
  vec3 p = place(aAt);
  vec3 eye = normalize((uView * vec4(p, 1.0)).xyz);
  vEdge = 1.0 - abs(dot(normalize(mat3(uView) * aNormal), eye));
  gl_Position = toClip(p);
}`;

const FACE_FRAGMENT = `#version 300 es
precision mediump float;
in float vEdge;
uniform vec3 uColor;
uniform float uAlpha, uGlow;
out vec4 color;
void main() {
  float a = uAlpha * mix(0.35, 1.0, vEdge * vEdge); // like glass: clearest when you look straight at it
  color = vec4(uColor * a, a * mix(1.0, 0.55, uGlow));
}`;

const UNIFORMS = ["uView", "uProj", "uLow", "uSize", "uIntoLow", "uIntoSize", "uStretch", "uScreen", "uWidth", "uReveal", "uColor", "uAlpha", "uGlow"] as const;

interface Program {
  program: WebGLProgram;
  u: Partial<Record<(typeof UNIFORMS)[number], WebGLUniformLocation>>;
}

interface Mesh {
  lines: WebGLVertexArrayObject;
  pieces: number;
  faces: WebGLVertexArrayObject;
  corners: number;
}

/** [from, to, where on its path it begins and ends] for every piece of a picture's lines. */
export function linePieces({ v, e }: Picture): Float32Array {
  const at = (i: number) => toScene(v.slice(i * 3, i * 3 + 3));
  const out: number[] = [];
  for (const path of e) {
    const points = path.map(at);
    const sizes = points.slice(1).map((p, i) => Math.hypot(...p.map((n, k) => n - points[i][k])));
    const total = sizes.reduce((a, b) => a + b, 0) || 1;
    let done = 0;
    sizes.forEach((size, i) => {
      out.push(...points[i], ...points[i + 1], done / total, (done += size) / total);
    });
  }
  return new Float32Array(out);
}

/** [corner, normal] for every corner of a picture's triangles. */
export function faceCorners({ v, t }: Picture): Float32Array {
  const out: number[] = [];
  for (let i = 0; i < t.length; i += 3) {
    const [a, b, c] = [0, 1, 2].map((k) => toScene(v.slice(t[i + k] * 3, t[i + k] * 3 + 3)));
    const [p, q] = [b.map((n, k) => n - a[k]), c.map((n, k) => n - a[k])];
    const normal = [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]];
    const size = Math.hypot(...normal) || 1;
    for (const corner of [a, b, c]) out.push(...corner, ...normal.map((n) => n / size));
  }
  return new Float32Array(out);
}

const sizeOf = ({ low, high }: Extent) => high.map((n, k) => n - low[k]) as Rgb;

export class Glass {
  private line: Program;
  private face: Program;
  private meshes = new Map<number, Mesh>();
  private colors: Record<Drawn["paint"], Rgb> = { ink: [0, 0, 0], line: [0, 0, 0], later: [0, 0, 0], hot: [0, 0, 0] };
  private glow = 0;

  constructor(
    private gl: WebGL2RenderingContext,
    private pictures: Picture[],
    private extents: Extent[],
  ) {
    this.line = this.program(LINE_VERTEX, LINE_FRAGMENT);
    this.face = this.program(FACE_VERTEX, FACE_FRAGMENT);
  }

  private program(vertex: string, fragment: string): Program {
    const program = link(this.gl, vertex, fragment);
    const u: Program["u"] = {};
    for (const name of UNIFORMS) u[name] = this.gl.getUniformLocation(program, name) ?? undefined;
    return { program, u };
  }

  setLook(look: Look, line: Rgb): void {
    this.colors = { ink: look.ink, line, later: look.later, hot: look.hot };
    this.glow = look.glow;
  }

  /** Made when it is first drawn: a visit sees few of the steps. */
  private mesh(index: number): Mesh {
    const known = this.meshes.get(index);
    if (known) return known;
    const { gl } = this;
    const buffer = (data: Float32Array, layout: number[], instanced: boolean) => {
      const vao = gl.createVertexArray()!;
      gl.bindVertexArray(vao);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      const stride = layout.reduce((a, b) => a + b, 0) * 4;
      let offset = 0;
      layout.forEach((size, location) => {
        gl.enableVertexAttribArray(location);
        gl.vertexAttribPointer(location, size, gl.FLOAT, false, stride, offset);
        if (instanced) gl.vertexAttribDivisor(location, 1);
        offset += size * 4;
      });
      return vao;
    };
    const [pieces, corners] = [linePieces(this.pictures[index]), faceCorners(this.pictures[index])];
    const mesh = {
      lines: buffer(pieces, [3, 3, 2], true),
      pieces: pieces.length / 8,
      faces: buffer(corners, [3, 3], false),
      corners: corners.length / 6,
    };
    this.meshes.set(index, mesh);
    return mesh;
  }

  draw(items: Drawn[], view: Float32Array, frame: Frame, width: number, height: number, ratio: number): void {
    const { gl } = this;
    const pass = ({ program, u }: Program, item: Drawn, alpha: number) => {
      gl.useProgram(program);
      gl.uniformMatrix4fv(u.uView!, false, view);
      gl.uniform4f(u.uProj!, (FOV * height) / width, FOV, frame.shift[0], frame.shift[1]);
      const own = this.extents[item.picture];
      const into = item.into ?? own;
      gl.uniform3fv(u.uLow!, own.low);
      gl.uniform3fv(u.uSize!, sizeOf(own));
      gl.uniform3fv(u.uIntoLow!, into.low);
      gl.uniform3fv(u.uIntoSize!, sizeOf(into));
      gl.uniform1f(u.uStretch!, item.stretch ?? 0);
      gl.uniform3fv(u.uColor!, this.colors[item.paint]);
      gl.uniform1f(u.uAlpha!, alpha);
      gl.uniform1f(u.uGlow!, this.glow);
    };
    for (const item of items) {
      const mesh = this.mesh(item.picture);
      if (item.fill > 0 && mesh.corners) {
        pass(this.face, item, item.fill);
        gl.bindVertexArray(mesh.faces);
        gl.drawArrays(gl.TRIANGLES, 0, mesh.corners);
      }
      pass(this.line, item, item.light);
      gl.uniform2f(this.line.u.uScreen!, (width * ratio) / 2, (height * ratio) / 2);
      gl.uniform1f(this.line.u.uWidth!, item.width * ratio);
      gl.uniform1f(this.line.u.uReveal!, item.reveal);
      gl.bindVertexArray(mesh.lines);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, mesh.pieces);
    }
  }
}
