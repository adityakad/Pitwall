// Draws the point cloud with WebGL2. No library: one buffer of points, one of curves, two draw calls.

import { TRACK_LENGTH } from "./car";
import { link } from "./gl";
import { type Picture, RECORDED, record, spotsFrom } from "../flight/picture";
import { FLOATS, type PointCloud } from "./points";

const VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 aCar;
layout(location=1) in vec3 aMap;
layout(location=2) in vec4 aMeta; // entry, part, seed, kind
layout(location=3) in vec2 aAxle;
uniform mat4 uView;
uniform vec4 uProj;      // x scale, y scale, x shift, y shift
uniform float uMorph, uSpin, uTravel, uTime, uPixels, uSelected, uSelect, uSearch, uDistance, uScan, uGlow, uOpacity, uLit;
uniform vec3 uInk, uHot, uFound, uCited, uGround, uLater;
uniform highp sampler2D uEntries; // per entry: found, cited, hovered, changes later
out vec4 vColor;

const float PI = 3.14159265;

void main() {
  float seed = aMeta.z;
  vec3 car = aCar;
  float fade = 1.0;
  if (aMeta.w > 0.5 && aMeta.w < 1.5) {
    float c = cos(uSpin), s = sin(uSpin);
    vec2 d = car.xy - aAxle;
    car.xy = aAxle + vec2(d.x * c + d.y * s, -d.x * s + d.y * c);
  } else if (aMeta.w > 1.5) {
    float L = ${TRACK_LENGTH.toFixed(1)};
    car.x = mod(car.x - uTravel + L * 0.5, L) - L * 0.5;
    fade = smoothstep(L * 0.5, L * 0.2, abs(car.x));
  }

  // each point leaves in its own time, on a swirl
  float t = clamp(uMorph * 1.5 - seed * 0.5, 0.0, 1.0);
  t = t * t * (3.0 - 2.0 * t);
  float burst = sin(t * PI);
  float a = seed * 61.0;
  vec3 kick = vec3(cos(a), sin(a * 1.7) * 0.8 + 0.25, sin(a));
  vec3 map = aMap * 2.5 + vec3(0.0, 0.7, 0.0);
  map += 0.012 * vec3(sin(uTime * 0.7 + a), cos(uTime * 0.6 + a * 2.0), sin(uTime * 0.5 + a * 3.0));
  vec3 p = mix(car, map, t) + kick * burst * (0.35 + seed * 0.9);
  float turn = burst * 0.9;
  p.xz = mat2(cos(turn), -sin(turn), sin(turn), cos(turn)) * p.xz;

  vec4 eye = uView * vec4(p, 1.0);
  float depth = max(0.2, -eye.z);
  gl_Position = vec4(eye.x * uProj.x + uProj.z * depth, eye.y * uProj.y + uProj.w * depth, depth * 0.01, depth);

  vec4 state = texelFetch(uEntries, ivec2(int(aMeta.x) & 63, int(aMeta.x) >> 6), 0);
  float onCar = 1.0 - t;
  bool power = aMeta.y > ${"POWER"}.0 - 0.5 && aMeta.y < ${"POWER"}.0 + 0.5;
  bool isGround = aMeta.w > 1.5;
  vec3 color = isGround ? uGround : uInk;
  if (power) color = mix(uInk, uHot, onCar);
  bool isWall = isGround && aCar.y > 0.0; // the pit wall stands far away, and should still be seen
  float light = isGround ? mix(isWall ? 1.5 : 0.62, 0.55, t) * mix(fade, 1.0, t) : mix(0.6, 0.5, t);
  if (power) light = mix(0.85, 0.5, t);
  float size = isGround ? 0.9 : 1.0;

  // a picked car part stands out, the rest steps back
  float same = abs(aMeta.y - uSelected) < 0.5 ? 1.0 : 0.0;
  float select = uSelect * onCar;
  light *= mix(1.0, mix(0.3, 1.9, same), select);
  size *= mix(1.0, mix(0.9, 1.35, same), select);
  color = mix(color, uHot, same * select * (1.0 - uLit));

  // rules that change in a later season come up one by one, and the rest steps back
  float later = state.a * onCar * smoothstep(0.0, 0.25, uLit * 1.25 - seed);
  light *= mix(1.0, mix(0.75, 0.5, uGlow), uLit * onCar * (1.0 - state.a));
  light = mix(light, 1.5 * (isGround ? fade : mix(1.0, mix(0.4, 1.2, same), select)), later);
  size *= 1.0 + 0.7 * later;
  color = mix(color, uLater, later);

  // on the map: what the search found, then what the answer cites
  float hit = max(state.r, max(state.g, state.b)) * t;
  light = mix(light * mix(1.0, mix(0.55, 0.4, uGlow), uSearch * t), 1.6, hit);
  size *= 1.0 + hit * 1.5;
  color = mix(color, uFound, max(state.r, state.b) * t);
  color = mix(color, uCited, state.g * t);

  // while searching, a wave of light runs out through the map
  float wave = smoothstep(0.16, 0.0, abs(length(aMap) - uScan)) * t * step(0.001, uScan);
  light += wave * 0.7;
  size += wave * 0.7;

  // nearer is brighter
  float near = clamp(1.0 + (uDistance - depth) * 0.14, isWall ? 0.5 : 0.4, 1.3);
  // on the map, points keep their size when the camera moves in
  size *= mix(1.0, uDistance / 12.0, t);
  gl_PointSize = clamp(size * uPixels * 25.0 / depth, 1.2, 30.0 * uPixels);
  float alpha = clamp(light * near, 0.0, 1.0) * uOpacity;
  vColor = vec4(color, alpha);
}`;

const FRAGMENT = `#version 300 es
precision mediump float;
in vec4 vColor;
uniform highp float uGlow; // same precision as in the vertex shader, or it will not link
out vec4 color;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = vColor.a * smoothstep(1.0, 0.25, d);
  color = vec4(vColor.rgb * a, a * mix(1.0, 0.3, uGlow)); // premultiplied; glow adds up
}`;

// The curves the points sit on, drawn faintly so the shape reads at a glance. They fade first
// when the car comes apart: the points are the rules, the curves only guide the eye.
const LINE_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 aCar;
layout(location=1) in vec3 aMeta; // part, axle xy (0 when it doesn't turn)
uniform mat4 uView;
uniform vec4 uProj;
uniform float uMorph, uSpin, uSelected, uSelect, uDistance, uOpacity, uLit;
uniform vec3 uInk, uHot;
out vec4 vColor;
void main() {
  vec3 car = aCar;
  if (aMeta.z > 0.0) {
    float c = cos(uSpin), s = sin(uSpin);
    vec2 d = car.xy - aMeta.yz;
    car.xy = aMeta.yz + vec2(d.x * c + d.y * s, -d.x * s + d.y * c);
  }
  vec4 eye = uView * vec4(car, 1.0);
  float depth = max(0.2, -eye.z);
  gl_Position = vec4(eye.x * uProj.x + uProj.z * depth, eye.y * uProj.y + uProj.w * depth, depth * 0.01, depth);
  float same = abs(aMeta.x - uSelected) < 0.5 ? 1.0 : 0.0;
  bool power = abs(aMeta.x - POWER.0) < 0.5;
  float light = mix(1.0, mix(0.35, 3.2, same), uSelect) * clamp(1.0 + (uDistance - depth) * 0.14, 0.35, 1.25);
  vColor = vec4(mix(uInk, uHot, max(power ? 1.0 : 0.0, same * uSelect) * (1.0 - uLit)), 0.15 * light * uOpacity * smoothstep(0.22, 0.0, uMorph));
}`;

const LINE_FRAGMENT = `#version 300 es
precision mediump float;
in vec4 vColor;
uniform highp float uGlow; // same precision as in the vertex shader, or it will not link
out vec4 color;
void main() {
  color = vec4(vColor.rgb * vColor.a, vColor.a * mix(1.0, 0.3, uGlow));
}`;

export type Rgb = [number, number, number];

export interface Look {
  ink: Rgb;
  hot: Rgb;
  found: Rgb;
  cited: Rgb;
  ground: Rgb;
  later: Rgb; // rules that change in a later season
  glow: number; // 1 on dark: light adds up; 0 on light: ink on paper
}

export interface Frame {
  yaw: number;
  pitch: number;
  distance: number;
  target: [number, number, number];
  shift: [number, number]; // where the target sits on screen, in units of half the canvas
  morph: number; // 0 car, 1 map
  spin: number;
  travel: number;
  time: number;
  selected: number; // part index
  select: number; // 0..1
  search: number; // 0..1: the rest of the map steps back while results are shown
  scan: number; // radius of the wave of light while searching; 0 for none
  opacity: number;
  traced: number; // 0..1: how much of the curves the points sit on can be seen
  lit: number; // 0..1: how far the rules that change have come up
  fine: number; // size of the points; below 1 for a small picture
}

export const FOV = 1 / Math.tan((30 * Math.PI) / 180 / 2);

/** View matrix (column-major) for a camera orbiting `target`. */
export function viewMatrix({ yaw, pitch, distance, target }: Pick<Frame, "yaw" | "pitch" | "distance" | "target">): Float32Array {
  const [cy, sy, cp, sp] = [Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch)];
  const back = [cp * sy, sp, cp * cy];
  const right = [cy, 0, -sy];
  const up = [-sp * sy, cp, -sp * cy];
  const eye = target.map((t, i) => t + back[i] * distance);
  const dot = (a: number[]) => -(a[0] * eye[0] + a[1] * eye[1] + a[2] * eye[2]);
  return new Float32Array([
    right[0], up[0], back[0], 0,
    right[1], up[1], back[1], 0,
    right[2], up[2], back[2], 0,
    dot(right), dot(up), dot(back), 1,
  ]);
}

/** World point -> [x, y, depth] in CSS pixels. Matches the vertex shader. */
export function projectPoint(m: Float32Array, frame: Frame, width: number, height: number, p: ArrayLike<number>, o = 0): [number, number, number] {
  const [x, y, z] = [p[o], p[o + 1], p[o + 2]];
  const ex = m[0] * x + m[4] * y + m[8] * z + m[12];
  const ey = m[1] * x + m[5] * y + m[9] * z + m[13];
  const depth = Math.max(0.2, -(m[2] * x + m[6] * y + m[10] * z + m[14]));
  const nx = (ex * FOV * height) / width / depth + frame.shift[0];
  const ny = (ey * FOV) / depth + frame.shift[1];
  return [((nx + 1) / 2) * width, ((1 - ny) / 2) * height, depth];
}

/** Where an entry sits on the map, in world units (the shader's `map`, without the drift). */
export const mapPosition = (p: readonly [number, number, number]): [number, number, number] => [p[0] * 2.5, p[1] * 2.5 + 0.7, p[2] * 2.5];

const UNIFORMS = ["uView", "uProj", "uMorph", "uSpin", "uTravel", "uTime", "uPixels", "uSelected", "uSelect", "uSearch", "uDistance", "uScan", "uGlow", "uOpacity", "uLit", "uInk", "uHot", "uFound", "uCited", "uGround", "uLater", "uEntries"] as const;

interface Pass {
  program: WebGLProgram;
  vao: WebGLVertexArrayObject;
  u: Partial<Record<(typeof UNIFORMS)[number], WebGLUniformLocation>>;
}

export class Renderer {
  private points: Pass;
  private curves: Pass;
  private states: Uint8Array;
  private rows: number;
  private drawn = { width: 0, height: 0, ratio: 1 };

  /** null when the browser has no WebGL2: the page then shows without the scene. */
  static create(canvas: HTMLCanvasElement, cloud: PointCloud, entries: number, powerPart: number): Renderer | null {
    const gl = canvas.getContext("webgl2", { alpha: true, antialias: false, premultipliedAlpha: true });
    if (!gl) return null;
    try {
      return new Renderer(gl, cloud, entries, powerPart);
    } catch (err) {
      console.warn("PitWall: scene unavailable", err);
      return null;
    }
  }

  private constructor(
    readonly gl: WebGL2RenderingContext,
    private cloud: PointCloud,
    entries: number,
    powerPart: number,
  ) {
    const power = (source: string) => source.replaceAll("POWER", String(powerPart));
    this.points = this.pass(power(VERTEX), FRAGMENT, cloud.data, FLOATS, [[3, 0], [3, 3], [4, 6], [2, 10]], RECORDED);
    this.curves = this.pass(power(LINE_VERTEX), LINE_FRAGMENT, cloud.curves, 6, [[3, 0], [3, 3]]);

    this.rows = Math.ceil(entries / 64);
    this.states = new Uint8Array(64 * this.rows * 4);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    this.uploadStates();
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  /** Compile a program and lay out its interleaved buffer: [size, offset] per attribute. */
  private pass(vertex: string, fragment: string, data: Float32Array, stride: number, layout: [number, number][], recorded?: string[]): Pass {
    const { gl } = this;
    const program = link(gl, vertex, fragment, recorded);
    const vao = gl.createVertexArray()!;
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    layout.forEach(([size, offset], location) => {
      gl.enableVertexAttribArray(location);
      gl.vertexAttribPointer(location, size, gl.FLOAT, false, stride * 4, offset * 4);
    });
    const u: Pass["u"] = {};
    for (const name of UNIFORMS) u[name] = gl.getUniformLocation(program, name) ?? undefined;
    return { program, vao, u };
  }

  setLook(look: Look): void {
    const { gl } = this;
    for (const { program, u } of [this.points, this.curves]) {
      gl.useProgram(program);
      for (const [name, value] of [["uInk", look.ink], ["uHot", look.hot], ["uFound", look.found], ["uCited", look.cited], ["uGround", look.ground], ["uLater", look.later]] as const) {
        if (u[name]) gl.uniform3fv(u[name], value);
      }
      if (u.uGlow) gl.uniform1f(u.uGlow, look.glow);
    }
  }

  /** Highlight levels (0..1) for entries; everything else is reset. */
  setEntries(levels: Map<number, { found: number; cited: number; hovered: number }>, later: Iterable<number> = []): void {
    this.states.fill(0);
    for (const [i, s] of levels) this.states.set([s.found * 255, s.cited * 255, s.hovered * 255], i * 4);
    for (const i of later) this.states[i * 4 + 3] = 255;
    this.uploadStates();
  }

  private uploadStates(): void {
    const { gl } = this;
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 64, this.rows, 0, gl.RGBA, gl.UNSIGNED_BYTE, this.states);
  }

  draw(frame: Frame, width: number, height: number, pixelRatio: number): Float32Array {
    const { gl } = this;
    const [w, h] = [Math.round(width * pixelRatio), Math.round(height * pixelRatio)];
    const canvas = gl.canvas as HTMLCanvasElement;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    const view = viewMatrix(frame);
    const values: Partial<Record<(typeof UNIFORMS)[number], number>> = {
      uMorph: frame.morph,
      uSpin: frame.spin,
      uTravel: frame.travel,
      uTime: frame.time,
      uPixels: pixelRatio * Math.min(1.25, Math.max(0.85, height / 860)) * frame.fine,
      uSelected: frame.selected,
      uSelect: frame.select,
      uSearch: frame.search,
      uDistance: frame.distance,
      uScan: frame.scan,
      uOpacity: frame.opacity,
      uLit: frame.lit,
    };
    const use = ({ program, vao, u }: Pass) => {
      gl.useProgram(program);
      gl.bindVertexArray(vao);
      if (u.uView) gl.uniformMatrix4fv(u.uView, false, view);
      if (u.uProj) gl.uniform4f(u.uProj, (FOV * height) / width, FOV, frame.shift[0], frame.shift[1]);
      for (const [name, value] of Object.entries(values)) {
        const at = u[name as keyof typeof values];
        if (at) gl.uniform1f(at, value);
      }
    };
    if (frame.morph < 0.22) {
      use(this.curves);
      gl.uniform1f(this.curves.u.uOpacity!, frame.opacity * frame.traced);
      gl.drawArrays(gl.LINES, 0, this.cloud.curves.length / 6);
    }
    use(this.points);
    gl.drawArrays(gl.POINTS, 0, this.cloud.count);
    this.drawn = { width, height, ratio: pixelRatio };
    return view;
  }

  /** The points as they were last drawn, for the way to the next page. */
  picture(shade?: (x: number) => number): Picture | null {
    const { gl, points, cloud } = this;
    if (!this.drawn.width) return null;
    gl.useProgram(points.program);
    gl.bindVertexArray(points.vao);
    const raw = record(gl, cloud.count, () => gl.drawArrays(gl.POINTS, 0, cloud.count));
    return raw && { spots: spotsFrom(raw, this.drawn, undefined, shade), lines: true };
  }

  dispose(): void {
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
  }
}
