// Draws the starting grid with WebGL2: one car, drawn once for each place on the grid, the track,
// the people and the lights. Everything is made of points, like the car on the front page.

import { type Vec3, carStrokes } from "../scene/car";
import { type Picture, RECORDED, SPOT, joined, record, spotsFrom } from "../flight/picture";
import { link } from "../scene/gl";
import { readColor } from "../scene/look";
import { PARTS } from "../scene/parts";
import { along, random } from "../scene/points";
import { FOV, viewMatrix } from "../scene/renderer";
import { CARS, type CarState, GANTRY, LEAVE, type Lamps, PEOPLE, type Pose, type Role, slotX, slotZ } from "./story";

const WALL = 8.6; // z of the pit wall
const EDGE = 6.6; // z of the white lines
const GLOW = 40; // px: a point this large is a glow, not a point

const HEAD = `#version 300 es
precision highp float;
uniform mat4 uView;
uniform vec4 uProj; // x scale, y scale, x shift, y shift
uniform float uPixels, uGlow, uPlace;
uniform vec3 uInk, uHot, uWarm, uGround, uGo, uBlue;
uniform vec3 uLamps; // red (how many), green, blue: 0 to 1
out vec4 vColor;
float place(vec3 world) {
  vec4 eye = uView * vec4(world, 1.0);
  float depth = max(0.05, -eye.z);
  gl_Position = vec4(eye.x * uProj.x + uProj.z * depth, eye.y * uProj.y + uProj.w * depth, depth * 0.001, depth);
  if (eye.z > -0.3) gl_Position = vec4(2.0, 2.0, 2.0, 1.0); // behind the camera
  return depth;
}
float haze(float depth) { return exp(-depth * 0.008); }
/** What the lights do to everything around them. */
vec3 lit(vec3 color, vec3 world) {
  float near = exp(-length(world - vec3(${GANTRY.toFixed(1)}, 4.0, 0.0)) * 0.035);
  color = mix(color, uHot, min(0.85, uLamps.x * near * 1.5));
  color = mix(color, uGo, min(0.7, uLamps.y * near * 1.1));
  return mix(color, uBlue, uLamps.z * 0.85 * exp(-abs(${WALL.toFixed(1)} - world.z) * 0.22));
}
void sized(float size, float depth) { gl_PointSize = clamp(size * uPixels * 21.0 / depth, 1.25 * uPixels, 9.0 * uPixels); }
`;

const CAR = `${HEAD}
layout(location=0) in vec3 aAt;
layout(location=1) in vec3 aMeta; // seed, engine, wheel
layout(location=2) in vec2 aAxle;
layout(location=3) in vec4 iCar;   // x, z, spin, speed
layout(location=4) in vec3 iState; // blankets, engine, shown
uniform float uLine;
void main() {
  float seed = aMeta.x;
  vec3 p = aAt;
  float blanket = 0.0;
  if (aMeta.z > 0.5) {
    vec2 d = p.xy - aAxle;
    blanket = iState.x * smoothstep(0.24, 0.3, length(d));
    d *= 1.0 + 0.07 * blanket;
    float c = cos(iCar.z), s = sin(iCar.z);
    p.xy = aAxle + vec2(d.x * c + d.y * s, -d.x * s + d.y * c);
  }
  p.x -= seed * seed * iCar.w * 0.05 * (1.0 - uLine); // speed smears the points
  vec3 world = p + vec3(iCar.x, 0.0, iCar.y);
  float depth = place(world);
  // far away, a car needs fewer points
  float keep = clamp(26.0 / depth, 0.22, 1.0);
  if (seed > keep) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
  float hot = aMeta.y * iState.y;
  vec3 color = mix(mix(uInk, uHot, hot), uWarm, blanket);
  float light = mix(0.62, 1.15, max(hot, blanket * 0.8)) * haze(depth) * iState.z;
  if (uLine > 0.5) light *= 0.17 * (1.0 - 0.7 * min(1.0, iCar.w * 0.05));
  sized(1.0 + 0.5 * max(hot, blanket * 0.5), depth);
  vColor = vec4(lit(color, world), clamp(light, 0.0, 1.0));
}`;

const WORLD = `${HEAD}
layout(location=0) in vec3 aAt;
layout(location=1) in float aLight;
void main() {
  float depth = place(aAt);
  sized(1.5, depth);
  vColor = vec4(lit(mix(uGround, uInk, 0.35), aAt), clamp(aLight * 1.9 * haze(depth), 0.0, 1.0));
}`;

const PEOPLE_VERTEX = `${HEAD}
layout(location=0) in vec3 aAt;   // where they stand
layout(location=1) in vec3 aBody; // the point's place on the body
layout(location=2) in vec4 aWhen; // come, leave, gone, seed
uniform float uShade;
void main() {
  float here = smoothstep(aWhen.x, aWhen.x + 0.12, uPlace);
  float way = clamp((uPlace - aWhen.y) / (aWhen.z - aWhen.y), 0.0, 1.0);
  vec3 p = aAt;
  p.z = mix(p.z, ${(WALL + 1.5).toFixed(1)}, way * way * (3.0 - 2.0 * way));
  p.x += way * (aWhen.w - 0.5) * 9.0;
  float walking = step(0.001, way) * step(way, 0.999);
  p += aBody + vec3(0.0, abs(sin(way * 60.0 + aWhen.w * 40.0)) * 0.04 * walking, 0.0);
  float depth = place(p);
  sized(1.25, depth);
  float light = 0.95 * here * (1.0 - smoothstep(0.75, 1.0, way)) * haze(depth);
  vColor = vec4(lit(mix(uInk, uGround, 0.6 * aWhen.w), p), light);
}`;

const LAMPS = `${HEAD}
layout(location=0) in vec3 aAt;
layout(location=1) in vec3 aMeta; // group (0-4 red, 5 green, 6 blue), size in metres, halo
uniform float uRed, uGreen, uBluePanels, uHeight;
out float vHalo;
void main() {
  float depth = place(aAt);
  float on = aMeta.x < 4.5 ? step(aMeta.x + 0.5, uRed) : aMeta.x < 5.5 ? uGreen : uBluePanels;
  vec3 color = aMeta.x < 4.5 ? uHot : aMeta.x < 5.5 ? uGo : uBlue;
  gl_PointSize = clamp(aMeta.y * uProj.y * uHeight / depth, 1.2, 420.0);
  vHalo = aMeta.z;
  float off = aMeta.z > 0.5 ? 0.0 : 0.3;
  vColor = vec4(mix(uGround, color, on), mix(off, aMeta.z > 0.5 ? mix(0.12, 0.34, uGlow) : 1.0, on) * mix(1.0, haze(depth), 0.5));
}`;

const FRAGMENT = `#version 300 es
precision mediump float;
in vec4 vColor;
uniform highp float uGlow;
out vec4 color;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = vColor.a * smoothstep(1.0, 0.25, d);
  color = vec4(vColor.rgb * a, a * mix(1.0, 0.3, uGlow)); // premultiplied; glow adds up
}`;

const LINE_FRAGMENT = `#version 300 es
precision mediump float;
in vec4 vColor;
uniform highp float uGlow;
out vec4 color;
void main() { color = vec4(vColor.rgb * vColor.a, vColor.a * mix(1.0, 0.3, uGlow)); }`;

const LAMP_FRAGMENT = `#version 300 es
precision mediump float;
in vec4 vColor;
in float vHalo;
uniform highp float uGlow;
out vec4 color;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = vColor.a * (vHalo > 0.5 ? pow(max(0.0, 1.0 - d), 2.4) : smoothstep(1.0, 0.5, d));
  color = vec4(vColor.rgb * a, a * mix(1.0, 0.3, uGlow));
}`;

interface Pass {
  program: WebGLProgram;
  vao: WebGLVertexArrayObject;
  count: number;
  at: (name: string) => WebGLUniformLocation | null;
}

export interface GridFrame {
  pose: Pose;
  shift: [number, number]; // where the target sits on screen, in units of half the canvas
  place: number; // in the story, for the people
  cars: (CarState & { spin: number })[];
  lamps: Lamps;
}

export class GridRenderer {
  private cars: Pass;
  private frames: Pass; // the curves of the cars
  private world: Pass;
  private people: Pass;
  private lamps: Pass;
  private instances = new Float32Array(CARS * 7);
  private instanceBuffer: WebGLBuffer;
  private drawn = { width: 0, height: 0, ratio: 1 };
  private onTrack = false; // whether there are any cars to be seen

  /** null when the browser has no WebGL2: the page then tells the story without the picture. */
  static create(canvas: HTMLCanvasElement, detail: number): GridRenderer | null {
    const gl = canvas.getContext("webgl2", { alpha: true, antialias: false, premultipliedAlpha: true });
    if (!gl) return null;
    try {
      return new GridRenderer(gl, detail);
    } catch (err) {
      console.warn("PitWall: grid unavailable", err);
      return null;
    }
  }

  private constructor(
    private gl: WebGL2RenderingContext,
    detail: number,
  ) {
    const { points, curves } = carGeometry(detail);
    this.instanceBuffer = gl.createBuffer()!;
    this.cars = this.pass(CAR, FRAGMENT, points, [3, 3, 2], true);
    this.frames = this.pass(CAR, LINE_FRAGMENT, curves, [3, 3, 2], true);
    this.world = this.pass(WORLD, FRAGMENT, worldPoints(), [3, 1]);
    this.people = this.pass(PEOPLE_VERTEX, FRAGMENT, crowd(), [3, 3, 4]);
    this.lamps = this.pass(LAMPS, LAMP_FRAGMENT, lampPoints(), [3, 3]);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  private pass(vertex: string, fragment: string, data: Float32Array, sizes: number[], instanced = false): Pass {
    const { gl } = this;
    const program = link(gl, vertex, fragment, fragment === LINE_FRAGMENT ? undefined : RECORDED);
    const vao = gl.createVertexArray()!;
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    const stride = sizes.reduce((a, b) => a + b, 0);
    let offset = 0;
    sizes.forEach((size, i) => {
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i, size, gl.FLOAT, false, stride * 4, offset * 4);
      offset += size;
    });
    if (instanced) {
      gl.bindBuffer(gl.ARRAY_BUFFER, this.instanceBuffer);
      gl.bufferData(gl.ARRAY_BUFFER, this.instances.byteLength, gl.DYNAMIC_DRAW);
      for (const [i, size, start] of [[3, 4, 0], [4, 3, 4]]) {
        gl.enableVertexAttribArray(i);
        gl.vertexAttribPointer(i, size, gl.FLOAT, false, 28, start * 4);
        gl.vertexAttribDivisor(i, 1);
      }
    }
    const found = new Map<string, WebGLUniformLocation | null>();
    const at = (name: string) => {
      if (!found.has(name)) found.set(name, gl.getUniformLocation(program, name));
      return found.get(name)!;
    };
    return { program, vao, count: data.length / stride, at };
  }

  /** Colours from the stylesheet: they follow the light or dark theme. */
  setLook(el: Element): void {
    const { gl } = this;
    const style = getComputedStyle(el);
    const colors = { uInk: "--scene-ink", uHot: "--scene-hot", uWarm: "--scene-later", uGround: "--scene-ground", uGo: "--scene-go", uBlue: "--scene-blue" };
    for (const { program, at } of [this.cars, this.frames, this.world, this.people, this.lamps]) {
      gl.useProgram(program);
      for (const [uniform, name] of Object.entries(colors)) gl.uniform3fv(at(uniform), readColor(style, name));
      gl.uniform1f(at("uGlow"), Number(style.getPropertyValue("--scene-glow")));
    }
  }

  draw(frame: GridFrame, width: number, height: number, ratio: number): void {
    const { gl } = this;
    const [w, h] = [Math.round(width * ratio), Math.round(height * ratio)];
    const canvas = gl.canvas as HTMLCanvasElement;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);

    frame.cars.forEach((c, i) => {
      this.instances.set([c.x, c.z, c.spin, c.speed, c.blankets, c.engine, c.shown], i * 7);
    });
    gl.bindBuffer(gl.ARRAY_BUFFER, this.instanceBuffer);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.instances);

    const view = viewMatrix(frame.pose);
    const use = ({ program, vao, at }: Pass) => {
      gl.useProgram(program);
      gl.bindVertexArray(vao);
      gl.uniformMatrix4fv(at("uView"), false, view);
      gl.uniform4f(at("uProj"), (FOV * height) / width, FOV, frame.shift[0], frame.shift[1]);
      gl.uniform1f(at("uPixels"), ratio * Math.min(1.2, Math.max(0.8, height / 860)));
      gl.uniform1f(at("uPlace"), frame.place);
      gl.uniform3f(at("uLamps"), frame.lamps.red / 5, frame.lamps.green, frame.lamps.blue);
    };
    use(this.world);
    gl.drawArrays(gl.POINTS, 0, this.world.count);
    use(this.frames);
    gl.uniform1f(this.frames.at("uLine"), 1);
    gl.drawArraysInstanced(gl.LINES, 0, this.frames.count, CARS);
    use(this.cars);
    gl.uniform1f(this.cars.at("uLine"), 0);
    gl.drawArraysInstanced(gl.POINTS, 0, this.cars.count, CARS);
    use(this.people);
    gl.drawArrays(gl.POINTS, 0, this.people.count);
    use(this.lamps);
    gl.uniform1f(this.lamps.at("uRed"), frame.lamps.red);
    gl.uniform1f(this.lamps.at("uGreen"), frame.lamps.green);
    gl.uniform1f(this.lamps.at("uBluePanels"), frame.lamps.blue);
    gl.uniform1f(this.lamps.at("uHeight"), h / 2);
    gl.drawArrays(gl.POINTS, 0, this.lamps.count);
    this.drawn = { width, height, ratio };
    this.onTrack = frame.cars.some((c) => c.shown > 0);
  }

  /** The points as they were last drawn, for the way to the next page. The glow around the lamps
   * stays behind. */
  picture(): Picture | null {
    const { gl } = this;
    if (!this.drawn.width) return null;
    const lists: Float32Array[] = [];
    for (const pass of [this.cars, this.world, this.people, this.lamps]) {
      if (pass === this.cars && !this.onTrack) continue;
      const copies = pass === this.cars ? CARS : 1;
      gl.useProgram(pass.program);
      gl.bindVertexArray(pass.vao);
      const raw = record(gl, pass.count * copies, () => {
        if (copies > 1) gl.drawArraysInstanced(gl.POINTS, 0, pass.count, copies);
        else gl.drawArrays(gl.POINTS, 0, pass.count);
      });
      if (!raw) return null;
      lists.push(spotsFrom(raw, this.drawn));
    }
    const spots = joined(lists);
    for (let i = 0; i < spots.length; i += SPOT) if (spots[i + 2] > GLOW) spots[i + 6] = 0;
    return { spots, lines: false };
  }

  dispose(): void {
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
  }
}

// --- what is drawn ---------------------------------------------------------------------------

const ENGINE_PARTS = new Set(["power-unit"]);

/** The car's points and curves: place, [seed, engine, wheel], axle. */
export function carGeometry(count: number): { points: Float32Array; curves: Float32Array } {
  const rand = random(7);
  const strokes = carStrokes();
  const out: number[] = [];
  const share = strokes.reduce((n, s) => n + sizeOf(s.points) * s.weight, 0);
  for (const { key } of PARTS) {
    const own = strokes.filter((s) => s.part === key);
    const size = own.reduce((n, s) => n + sizeOf(s.points) * s.weight, 0);
    for (const { position, axle } of along(own, Math.round((count * size) / share))) {
      out.push(...position, rand(), ENGINE_PARTS.has(key) ? 1 : 0, axle ? 1 : 0, ...(axle ?? [0, 0]));
    }
  }
  const curves: number[] = [];
  for (const { part, points, axle } of strokes) {
    for (let i = 1; i < points.length; i++) {
      for (const p of [points[i - 1], points[i]]) {
        curves.push(...p, 0, ENGINE_PARTS.has(part) ? 1 : 0, axle ? 1 : 0, ...(axle ?? [0, 0]));
      }
    }
  }
  return { points: new Float32Array(out), curves: new Float32Array(curves) };
}

const sizeOf = (points: Vec3[]) =>
  points.slice(1).reduce((n, p, i) => n + Math.hypot(p[0] - points[i][0], p[1] - points[i][1], p[2] - points[i][2]), 0);

/** Track, grid boxes, pit wall and the gantry. */
export function worldPoints(): Float32Array {
  const out: number[] = [];
  const line = (a: Vec3, b: Vec3, gap: number, light: number) => {
    const n = Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) / gap));
    for (let i = 0; i <= n; i++) out.push(...a.map((v, k) => v + ((b[k] - v) * i) / n), light);
  };
  const [from, to] = [-300, 520];
  for (const side of [-1, 1]) {
    line([from, 0, side * EDGE], [to, 0, side * EDGE], 0.35, 0.75);
    for (let x = from; x < to; x += 2.4) {
      line([x, 0, side * (EDGE + 0.25)], [x, 0, side * (EDGE + 1)], 0.19, 0.55);
      line([x, 0, side * (EDGE + 1)], [x + 1.2, 0, side * (EDGE + 1)], 0.24, 0.55);
    }
  }
  // the asphalt: a sparse scatter that shows how fast it goes by
  const rand = random(3);
  for (let i = 0; i < 5200; i++) out.push(from + rand() * (to - from), 0, (rand() * 2 - 1) * EDGE, 0.16 + rand() * 0.3);
  // the pit wall with its fence
  for (let x = from; x < to; x += 4) line([x, 0, WALL], [x, 2.6, WALL], 0.42, 0.3);
  line([from, 1.1, WALL], [to, 1.1, WALL], 0.5, 0.5);
  line([from, 2.6, WALL], [to, 2.6, WALL], 0.9, 0.3);
  // a box for each car: the front tyres go no further than its front line (Art. B5.11.1c)
  for (let i = 0; i < CARS; i++) {
    const [x, z] = [slotX(i) + 2.12, slotZ(i)];
    line([x, 0, z - 1.35], [x, 0, z + 1.35], 0.05, 1);
    line([x - 0.14, 0, z - 1.35], [x - 0.14, 0, z + 1.35], 0.05, 1);
    for (const side of [-1.35, 1.35]) line([x - 1.5, 0, z + side], [x, 0, z + side], 0.07, 0.9);
  }
  // the start line
  for (const x of [5.5, 5.75, 6]) line([x, 0, -EDGE], [x, 0, EDGE], 0.09, 0.8);
  // the gantry: two towers and a truss across the track
  for (const z of [-WALL, WALL]) {
    for (const [dx, dz] of [[-0.4, -0.4], [0.4, -0.4], [-0.4, 0.4], [0.4, 0.4]]) line([GANTRY + dx, 0, z + dz], [GANTRY + dx, 7.4, z + dz], 0.16, 0.6);
    for (let y = 0; y < 7; y += 1.1) line([GANTRY - 0.4, y, z - 0.4], [GANTRY + 0.4, y + 1.1, z + 0.4], 0.16, 0.45);
  }
  for (const [dx, y] of [[-0.4, 6.3], [0.4, 6.3], [-0.4, 7.4], [0.4, 7.4]]) line([GANTRY + dx, y, -WALL], [GANTRY + dx, y, WALL], 0.16, 0.6);
  for (let z = -WALL; z < WALL; z += 1.075) line([GANTRY - 0.4, 6.3, z], [GANTRY - 0.4, 7.4, z + 1.075], 0.14, 0.45);
  return new Float32Array(out);
}

/** The points of a body: legs, arms, shoulders and a head, 1.75 m tall. */
const BODY: Vec3[] = [
  ...[0, 0.17, 0.34, 0.51, 0.68, 0.85].flatMap((y): Vec3[] => [[0, y, -0.11 + y * 0.05], [0, y, 0.11 - y * 0.05]]),
  ...[0.95, 1.08, 1.21, 1.34].flatMap((y): Vec3[] => [[0.04, y, -0.13 - (y - 0.95) * 0.12], [0.04, y, 0.13 + (y - 0.95) * 0.12]]),
  ...[0.9, 1.05, 1.2, 1.35].flatMap((y): Vec3[] => [[0.03, y, -0.3 + (y - 0.9) * 0.12], [0.03, y, 0.3 - (y - 0.9) * 0.12]]),
  ...[-0.16, -0.08, 0, 0.08, 0.16].map((z): Vec3 => [0, 1.44, z]),
  ...[0, 1, 2, 3, 4, 5, 6].map((n): Vec3 => [0, 1.64 + 0.11 * Math.cos((n / 7) * Math.PI * 2), 0.09 * Math.sin((n / 7) * Math.PI * 2)]),
];

/** Who stands around the cars: guests further out, the crew at the wheels. */
export function crowd(): Float32Array {
  const rand = random(11);
  const out: number[] = [];
  for (let car = 0; car < CARS; car++) {
    for (const role of ["guest", "extra", "crew"] as Role[]) {
      for (let n = 0; n < PEOPLE[role]; n++) {
        const [come, go, gone] = [0.8 + rand() * 0.18, ...LEAVE[role]];
        const later = rand() * (gone - go) * 0.45;
        const seed = rand();
        let at: Vec3;
        if (role === "crew") {
          const corner = n % 4; // two at each wheel
          at = [slotX(car) + (corner < 2 ? 1.7 : -1.7) + (n < 4 ? 0.45 : -0.45), 0, slotZ(car) + (corner % 2 ? 1.3 : -1.3)];
        } else {
          const turn = rand() * Math.PI * 2;
          const far = role === "extra" ? 1 : 1.25 + rand() * 0.3;
          at = [slotX(car) + Math.cos(turn) * 3.4 * far, 0, slotZ(car) + Math.sin(turn) * 1.9 * far];
        }
        const face = rand() * Math.PI;
        const [c, s] = [Math.cos(face), Math.sin(face)];
        const tall = 0.94 + rand() * 0.1;
        for (const [x, y, z] of BODY) {
          out.push(...at, x * c - z * s, y * tall, x * s + z * c, come, go + later, gone - (1 - seed) * 0.1, seed);
        }
      }
    }
  }
  return new Float32Array(out);
}

/** Discs of points, each with a halo: five red ones, a green pair under each, the blue panels. */
export function lampPoints(): Float32Array {
  const out: number[] = [];
  const disc = (x: number, y: number, z: number, radius: number, group: number) => {
    for (let ring = 0; ring <= 4; ring++) {
      const n = Math.max(1, ring * 8);
      for (let i = 0; i < n; i++) {
        const a = (i / n) * Math.PI * 2;
        out.push(x, y + Math.sin(a) * (ring / 4) * radius, z + Math.cos(a) * (ring / 4) * radius, group, radius * 0.24, 0);
      }
    }
    out.push(x, y, z, group, radius * 7, 1);
  };
  for (let n = 0; n < 5; n++) {
    const z = (n - 2) * 1.35;
    disc(GANTRY - 0.6, 5.5, z, 0.5, n);
    disc(GANTRY - 0.6, 4.55, z, 0.2, 5);
  }
  for (let car = 0; car < CARS; car += 2) {
    for (const x of [slotX(car), slotX(car) - 8]) {
      for (let dx = -0.5; dx <= 0.5; dx += 0.125) for (let dy = -0.25; dy <= 0.25; dy += 0.125) out.push(x + dx, 1.75 + dy, WALL - 0.1, 6, 0.09, 0);
      out.push(x, 1.75, WALL - 0.1, 6, 3.4, 1);
    }
  }
  return new Float32Array(out);
}
