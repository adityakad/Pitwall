// The daily question's picture: every line of the rules is a point. Together they stand as a
// question mark; when the question is answered they fly out to the map of the rulebook, where the
// article that settles it lights up, and come together again as the answer.

import { loadAtlas } from "../atlas";
import { air, arrive } from "../flight/flight";
import { RECORDED, record, spotsFrom } from "../flight/picture";
import { link } from "../scene/gl";
import { readColor, readLook } from "../scene/look";
import { FLOATS, pointsOf, scattered } from "../scene/points";
import { FOV, type Frame, type Look, type Rgb, projectPoint, viewMatrix } from "../scene/renderer";
import { letters } from "./letters";

const STRIDE = 13;
const DISTANCE = 10;
const TRAIL = 9; // how many times the article's lines are drawn again behind themselves

const VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec4 aAsk;  // place in the question mark, light
layout(location=1) in vec4 aMap;  // place on the map, seed
layout(location=2) in vec4 aWord; // place in the answer, light; a line of the article: its number
layout(location=3) in float aLine; // 1 for a line of the article that settles it
uniform mat4 uView;
uniform vec4 uProj;
uniform vec4 uRail;    // where the article's lines go: first x, y, gap, how many in a row
uniform vec3 uSize;    // of the question mark, the map and the word
uniform vec3 uPointer; // place on the screen, strength
uniform float uHalo; // 1, or more for the light around the article's lines
uniform float uPhase, uTime, uPixels, uGlow, uOpacity, uSweep, uAspect, uFloor;
uniform vec3 uInk, uCited, uGo;
out vec4 vColor;

const float PI = 3.14159265;
float ease(float t) { t = clamp(t, 0.0, 1.0); return t * t * (3.0 - 2.0 * t); }

void main() {
  float seed = aMap.w;
  float a = seed * 61.0;
  // each point leaves in its own time; the article's lines lead
  float own = mix(seed, 0.15 * seed, aLine) * 0.5;
  float out_ = ease(uPhase * 1.5 - own);
  float in_ = ease((uPhase - 1.0) * 1.5 - own);

  vec3 ask = aAsk.xyz * uSize.x;
  vec3 map = aMap.xyz * uSize.y;
  vec3 word = aWord.xyz * uSize.z;
  if (aLine > 0.5) word = vec3(uRail.x + mod(aWord.x, uRail.w) * uRail.z, uRail.y - floor(aWord.x / uRail.w) * uRail.z, 0.0);

  vec3 kick = vec3(cos(a), sin(a * 1.7), sin(a)) * (0.4 + seed * 1.5);
  vec3 p = mix(mix(ask, map, out_), word, in_);
  p += kick * (sin(out_ * PI) + sin(in_ * PI) * 0.8);
  p += 0.008 * vec3(sin(uTime * 0.7 + a), cos(uTime * 0.6 + a * 2.0), sin(uTime * 0.5 + a * 3.0)) * (1.0 - 0.7 * aLine);

  vec4 eye = uView * vec4(p, 1.0);
  // the letters turn, the line under them stays level
  eye = mix(eye, vec4(word.xy, -${DISTANCE.toFixed(1)}, 1.0), aLine * in_);
  float depth = max(0.2, -eye.z);
  vec2 at = vec2(eye.x * uProj.x, eye.y * uProj.y) / depth + uProj.zw;

  // they make way for the pointer
  vec2 away = (at - uPointer.xy) * vec2(uAspect, 1.0);
  float gap = length(away);
  at += away / max(gap, 0.001) / vec2(uAspect, 1.0) * uPointer.z * 0.13 * (0.4 + seed) * smoothstep(0.3, 0.0, gap);

  float flying = max(sin(out_ * PI), sin(in_ * PI));
  float light = mix(mix(aAsk.w, 0.5, out_), aWord.w, in_);
  light = mix(light, 0.6, flying * 0.6);
  float near = clamp(1.0 + (${DISTANCE.toFixed(1)} - depth) * 0.22, 0.35, 1.5);
  float size = mix(1.9, 1.6, out_ * (1.0 - in_));
  vec3 color = uInk;

  // a light that wanders over the letters
  float sheen = smoothstep(0.55, 0.0, abs(at.x + at.y * 0.35 - sin(uTime * 0.45) * 1.1)) * (1.0 - flying);
  light *= 1.0 + 0.75 * sheen;
  size *= 1.0 + 0.22 * sheen;

  // light runs through the word when the answer was right
  float x = at.x * 0.5 + 0.5 - at.y * 0.12;
  float sweep = smoothstep(0.22, 0.0, abs(x - uSweep)) * in_;
  color = mix(color, uGo, sweep);
  light += sweep * 0.5;

  float found = aLine * smoothstep(0.35, 0.8, uPhase);
  color = mix(color, uCited, found);
  light = mix(light, 1.4, found);
  size = mix(size, mix(5.0, 7.0, in_) * uHalo, found);
  near = mix(near, 1.0, found);

  light *= mix(1.0, 0.3, smoothstep(uFloor, uFloor - 0.2, at.y)); // the text below stays readable

  gl_Position = vec4(at * depth, depth * 0.01, depth);
  gl_PointSize = clamp(size * uPixels * ${DISTANCE.toFixed(1)} / depth, 1.0, 40.0 * uPixels);
  vColor = vec4(color, clamp(light * near, 0.0, 1.0) * uOpacity);
}`;

const FRAGMENT = `#version 300 es
precision mediump float;
in vec4 vColor;
uniform highp float uGlow;
out vec4 color;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = vColor.a * smoothstep(1.0, 0.3, d);
  color = vec4(vColor.rgb * a, a * mix(1.0, 0.35, uGlow)); // premultiplied; glow adds up
}`;

const UNIFORMS = ["uView", "uProj", "uRail", "uSize", "uPointer", "uPhase", "uTime", "uPixels", "uGlow", "uOpacity", "uSweep", "uAspect", "uFloor", "uHalo", "uInk", "uCited", "uGo"] as const;

// How the points move: seconds, and the place they have reached (0 "?", 1 the map, 2 the answer).
type Step = [seconds: number, phase: number];
const OUT: Step[] = [[1.1, 1], [0.6, 1.05], [1.35, 2]];

/** Where the points are `t` seconds into a journey, and whether they have arrived. */
export function along(from: number, steps: Step[], t: number): { phase: number; done: boolean } {
  let at = from;
  for (const [seconds, phase] of steps) {
    if (t < seconds) {
      const x = t / seconds;
      return { phase: at + (phase - at) * x * x * (3 - 2 * x), done: false };
    }
    t -= seconds;
    at = phase;
  }
  return { phase: at, done: true };
}

/** The largest gap at which `count` dots fit in the strip, and how many go in a row. */
export function rail(count: number, width: number, height: number): { gap: number; columns: number } {
  for (let gap = 12; ; gap--) {
    const columns = Math.min(count, Math.max(1, Math.floor(width / gap)));
    if (Math.ceil(count / columns) * gap <= height || gap <= 4) return { gap, columns };
  }
}

export interface SwarmOptions {
  stage: HTMLElement; // where the letters stand
  rail: HTMLElement; // where the article's lines go
  tag: HTMLElement; // names the article while the points pass the map
  word: string;
  entry: string;
  answered: boolean; // open on the answer: this day was played before
  onReady: () => void;
  onLanded: () => void; // the answer can be read
  onFail: () => void;
}

export interface Swarm {
  answer(right: boolean): void;
  stop(): void;
}

export function startSwarm(canvas: HTMLCanvasElement, options: SwarmOptions): Swarm {
  const { stage, tag, onReady, onLanded, onFail } = options;
  const scheme = window.matchMedia("(prefers-color-scheme: dark)");
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let gone = false;
  let raf = 0;
  let gl: WebGL2RenderingContext | null = null;
  let awake = 0; // seconds left to draw
  let journey: { from: number; steps: Step[]; t: number } | null = null;
  let phase = options.answered ? 2 : 0;
  let landed = options.answered;
  let sweep = 0; // seconds since the light began to run; 0 for none
  let ready = false;
  const pointer = { x: 0, y: 0, on: 0, wanted: 0, yaw: 0, pitch: 0 };
  const wake = () => void (awake = Math.max(awake, 20));

  const move = (e: PointerEvent) => {
    const { left, top, width, height } = canvas.getBoundingClientRect();
    [pointer.x, pointer.y] = [((e.clientX - left) / width) * 2 - 1, 1 - ((e.clientY - top) / height) * 2];
    pointer.wanted = 1;
    if (!still) wake();
  };
  const leave = () => void (pointer.wanted = 0);

  async function begin() {
    const atlas = await loadAtlas();
    if (gone) return;
    const family = getComputedStyle(document.body).fontFamily;
    const cloud = atlas && pointsOf(atlas);
    const [ask, word] = cloud ? await Promise.all([letters("?", family, cloud.count), letters(options.word, family, cloud.count)]) : [];
    if (gone) return;
    gl = canvas.getContext("webgl2", { alpha: true, antialias: false, premultipliedAlpha: true });
    if (!atlas || !cloud || !ask || !word || !gl) return onFail();
    let program: WebGLProgram;
    try {
      program = link(gl, VERTEX, FRAGMENT, RECORDED);
    } catch (err) {
      console.warn("PitWall: picture unavailable", err);
      return onFail();
    }

    // the article's lines go last, so that they can be drawn again for their trail
    const article = atlas.index.get(options.entry);
    const own: number[] = [];
    const rest: number[] = [];
    for (let i = 0; i < cloud.count; i++) (cloud.data[i * FLOATS + 6] === article ? own : rest).push(i);
    const home = atlas.entries[article!].position;
    const data = new Float32Array(cloud.count * STRIDE);
    const places = scattered(cloud.count); // neighbours in the rules end up far apart in the letters
    const order = [...rest, ...own];
    order.forEach((line, i) => {
      const from = line * FLOATS;
      const mine = i >= rest.length;
      const place = places[i];
      data.set(ask.points.subarray(place * 4, place * 4 + 4), i * STRIDE);
      data.set([cloud.data[from + 3], cloud.data[from + 4], cloud.data[from + 5], cloud.data[from + 8]], i * STRIDE + 4);
      data.set(mine ? [i - rest.length, 0, 0, 1] : word.points.subarray(place * 4, place * 4 + 4), i * STRIDE + 8);
      data[i * STRIDE + 12] = mine ? 1 : 0;
    });

    gl.useProgram(program);
    gl.bindVertexArray(gl.createVertexArray());
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    [[4, 0], [4, 4], [4, 8], [1, 12]].forEach(([size, offset], i) => {
      gl!.enableVertexAttribArray(i);
      gl!.vertexAttribPointer(i, size, gl!.FLOAT, false, STRIDE * 4, offset * 4);
    });
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const u = Object.fromEntries(UNIFORMS.map((name) => [name, gl!.getUniformLocation(program, name)]));

    let look: Look;
    let go: Rgb;
    const relook = () => {
      look = readLook(canvas);
      go = readColor(getComputedStyle(canvas), "--scene-go");
      awake = Math.max(awake, 0.2);
    };
    relook();
    scheme.addEventListener("change", relook);
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);

    // the first thing to see is the map gathering into letters, unless the lines come from
    // another page: then the letters wait for them
    const landing = air.coming;
    let held = false;
    let opacity = still || landing ? 1 : 0;
    if (!still && !landing) {
      journey = { from: 1, steps: [[1.5, phase]], t: 0 };
      phase = 1;
    }
    wake();

    let last = performance.now();
    let time = 0;
    let turn = 0;
    let size = "";
    let drawn = { width: 0, height: 0, ratio: 1 };
    const picture = () => {
      if (!drawn.width) return null;
      const raw = record(gl!, cloud.count, () => gl!.drawArrays(gl!.POINTS, 0, cloud.count));
      return raw && { spots: spotsFrom(raw, drawn, order), lines: true };
    };
    const withdraw = air.offer(canvas, picture);
    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      if (held) return void (last = now);
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const { clientWidth: width, clientHeight: height } = canvas;
      const box = stage.getBoundingClientRect();
      const strip = options.rail.getBoundingClientRect();
      const origin = canvas.getBoundingClientRect();
      const seen = [width, height, box.top - origin.top, box.height, strip.top - origin.top].join();
      if (seen !== size) awake = Math.max(awake, 0.2);
      size = seen;
      if (journey) wake();
      if (!width || !height || origin.bottom < 0 || (awake -= dt) < 0) return;

      time += still ? 0 : dt;
      opacity = Math.min(1, opacity + dt * 1.6);
      if (journey) {
        journey.t += dt;
        const { phase: reached, done } = along(journey.from, journey.steps, journey.t);
        phase = reached;
        if (phase > 1.85 && !landed) {
          landed = true;
          onLanded();
        }
        if (done) journey = null;
      }
      if (sweep && phase > 1.8) sweep += dt;
      const follow = 1 - Math.exp(-dt * 4);
      if (!still) {
        pointer.on += (pointer.wanted * (journey ? 0 : 1) - pointer.on) * follow;
        pointer.yaw += (pointer.wanted * pointer.x * 0.4 + Math.sin(time * 0.5) * 0.16 - pointer.yaw) * follow;
        pointer.pitch += (pointer.wanted * -pointer.y * 0.14 + 0.05 - pointer.pitch) * follow;
        turn = Math.min(phase, 2) * Math.PI; // once around, by way of the map
      }

      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      const [w, h] = [Math.round(width * ratio), Math.round(height * ratio)];
      if (canvas.width !== w || canvas.height !== h) [canvas.width, canvas.height] = [w, h];
      const px = (2 * DISTANCE) / FOV / height; // world units per pixel at the letters
      const fit = (aspect: number, tallest: number) => Math.min(box.height * tallest, (box.width * 0.94) / aspect) * px;
      const middle = { x: box.left + box.width / 2 - origin.left, y: box.top + box.height / 2 - origin.top };
      const { gap, columns } = rail(own.length, strip.width, strip.height);

      gl!.viewport(0, 0, w, h);
      gl!.clear(gl!.COLOR_BUFFER_BIT);
      const matrix = viewMatrix({ yaw: pointer.yaw + turn, pitch: pointer.pitch, distance: DISTANCE, target: [0, 0, 0] });
      const shift = [(middle.x / width) * 2 - 1, 1 - (middle.y / height) * 2];
      const mapSize = Math.max(width * 0.42, box.height * 0.8) * px;
      gl!.uniformMatrix4fv(u.uView, false, matrix);
      gl!.uniform4f(u.uProj, (FOV * height) / width, FOV, shift[0], shift[1]);
      gl!.uniform4f(u.uRail, -((columns - 1) / 2) * gap * px, (middle.y - (strip.top - origin.top) - gap / 2) * px, gap * px, columns);
      gl!.uniform3f(u.uSize, fit(ask.aspect, 0.94), mapSize, fit(word.aspect, 0.72));
      gl!.uniform3f(u.uPointer, pointer.x, pointer.y, pointer.on);
      gl!.uniform1f(u.uTime, time);
      gl!.uniform1f(u.uPixels, ratio);
      gl!.uniform1f(u.uGlow, look.glow);
      gl!.uniform1f(u.uSweep, sweep ? sweep * 0.9 - 0.4 : -9);
      gl!.uniform1f(u.uAspect, width / height);
      gl!.uniform1f(u.uFloor, 1 - ((strip.bottom - origin.top) / height) * 2);
      gl!.uniform3f(u.uInk, ...look.ink);
      gl!.uniform3f(u.uCited, ...look.cited);
      gl!.uniform3f(u.uGo, ...go);
      const drawAt = (place: number, strength: number, first: number, count: number, halo = 1) => {
        gl!.uniform1f(u.uPhase, place);
        gl!.uniform1f(u.uHalo, halo);
        gl!.uniform1f(u.uOpacity, opacity * strength);
        gl!.drawArrays(gl!.POINTS, first, count);
      };
      if (journey && phase > 0.3) {
        for (let k = TRAIL; k > 0; k--) drawAt(Math.max(0, phase - k * 0.012), 0.5 * (1 - k / (TRAIL + 1)), rest.length, own.length);
      }
      const big = own.length < 5 ? 1.5 : 1; // a rule of one line should be seen as well
      if (phase > 0.5) drawAt(phase, 0.16, rest.length, own.length, 3.2 * big);
      drawAt(phase, 1, 0, cloud.count, big);
      drawn = { width, height, ratio };

      // the article's name, at its place on the map
      const [x, y] = projectPoint(matrix, { shift } as unknown as Frame, width, height, home.map((v) => v * mapSize));
      tag.style.transform = `translate(${x}px, ${y}px)`;
      tag.style.opacity = String(landed ? 0 : Math.max(0, 1 - Math.abs(phase - 1.03) / 0.12));
      if (!ready && landing) {
        held = true;
        arrive(canvas, picture(), () => (held = false));
      }
      if (!ready) onReady();
      ready = true;
    };
    raf = requestAnimationFrame(frame);

    dispose = () => {
      withdraw();
      scheme.removeEventListener("change", relook);
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
      gl!.getExtension("WEBGL_lose_context")?.loseContext();
    };
  }

  let dispose = () => {};
  void begin();
  return {
    answer(right) {
      if (landed) return;
      if (!ready || still) {
        journey = null;
        phase = 2;
        landed = true;
        awake = Math.max(awake, 0.3);
        return onLanded();
      }
      sweep = right ? 0.001 : 0;
      journey = { from: phase, steps: OUT, t: 0 };
    },
    stop() {
      gone = true;
      cancelAnimationFrame(raf);
      dispose();
    },
  };
}
