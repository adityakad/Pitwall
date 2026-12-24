// One movement from page to page. Every picture on the site is made of the lines of the rules, so
// when a page goes, its lines don't: they stay on the screen and fly to their places in the next
// picture, which takes over the moment they are there. A page without a picture gets none either:
// the lines go to the wordmark, and come out of it again. components/Flight.tsx says when a page
// goes; the scenes offer their pictures and wait for the lines to arrive.

import { RULE_LINES } from "../atlas";
import { link } from "../scene/gl";
import { readColor } from "../scene/look";
import type { Rgb } from "../scene/renderer";
import { type Pair, type Picture, RECORDED, SPOT, pair, record, spotsFrom, wind } from "./picture";
import { type Wordmark, wordmark } from "./places";

const SECONDS = 1.35;
const TRAIL = 4; // how many times the spots are drawn again behind themselves
const PATIENCE = 0.22; // seconds in the air before a page without a picture is taken for one
const LONGEST = 6; // seconds to wait for a picture that a page has promised
const FRESH = 4000; // ms after a change of page in which a picture is part of that change
const PAUSED_KEY = "pitwall:motion-paused";

const VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec3 aFrom; // place, size
layout(location=1) in vec4 aFromColor;
layout(location=2) in vec3 aTo;
layout(location=3) in vec4 aToColor;
uniform vec4 uCorners; // of the two pictures on the screen
uniform vec4 uWind;    // direction, where the first ones leave, how far to the last ones
uniform vec2 uScreen;
uniform float uWay, uLoose, uSince, uRatio, uLight;
uniform vec3 uInk;
out vec4 vColor;

const float PI = 3.14159265;
float chance(uint n) {
  n = (n ^ (n >> 16)) * 0x45d9f3bu;
  n = (n ^ (n >> 16)) * 0x45d9f3bu;
  return float((n ^ (n >> 16)) & 0xffffu) / 65535.0;
}

void main() {
  uint id = uint(gl_VertexID);
  float seed = chance(id + 1u), other = chance(id + 700001u);
  vec2 a = aFrom.xy + uCorners.xy;
  vec2 b = aTo.xy + uCorners.zw;
  float wave = clamp((dot(a, uWind.xy) - uWind.z) / uWind.w, 0.0, 1.0);
  float t = clamp(uWay * 1.5 - 0.34 * wave - 0.16 * seed, 0.0, 1.0);
  t = t * t * t * (t * (t * 6.0 - 15.0) + 10.0);
  float air = sin(t * PI);

  // they come loose and hover, then follow each other round a bend
  float turn = other * 2.0 * PI + uSince * (0.4 + seed);
  a += vec2(cos(turn), sin(turn)) * uLoose * (5.0 + 40.0 * seed * seed);
  vec2 way = b - a;
  vec2 p = mix(a, b, t);
  p += vec2(-way.y, way.x) * air * (0.05 + 0.24 * seed);
  p += vec2(cos(turn + t * 5.0), sin(turn + t * 5.0)) * air * (10.0 + 70.0 * other * other);

  float close = air * pow(other, 14.0); // a few pass right in front of you
  vec4 color = mix(aFromColor, aToColor, t);
  // in the air every line is lit, also one that comes from or goes to a dim place
  float lit = air * step(0.004, max(aFromColor.a, aToColor.a));
  color.rgb = mix(color.rgb, uInk, 0.45 * lit);
  color.a = mix(color.a, max(color.a, 0.85), lit);
  float size = mix(aFrom.z, aTo.z, t);
  size = mix(size, clamp(size, 1.9, 2.6), air);
  gl_Position = vec4(p.x / uScreen.x * 2.0 - 1.0, 1.0 - p.y / uScreen.y * 2.0, 0.0, 1.0);
  gl_PointSize = size * (1.0 + close * 4.0) * uRatio;
  vColor = vec4(color.rgb, color.a * (1.0 - 0.6 * close) * uLight);
}`;

const FRAGMENT = `#version 300 es
precision mediump float;
in vec4 vColor;
uniform highp float uGlow;
out vec4 color;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float a = vColor.a * smoothstep(1.0, 0.25, d);
  color = vec4(vColor.rgb * a, a * mix(1.0, 0.3, uGlow)); // as in the scenes
}`;

type Corner = readonly [number, number];
const cornerOf = (el: Element): Corner => {
  const { left, top } = el.getBoundingClientRect();
  return [left, top];
};

interface Goal {
  el: Element;
  corner: Corner;
  fade: number; // seconds in which the spots go out once they are there; 0: a scene takes over
  onArrival: () => void;
}

/** Everything that is in the air. */
interface Swarm {
  corner: Corner;
  spots: Pair;
  wind: ReturnType<typeof wind>;
  goal: Goal | null; // null: the next page hasn't said yet
  way: number; // 0 to 1
  since: number; // seconds in the air
  after: number; // seconds since the arrival
}

class Air {
  private canvas: HTMLCanvasElement | null = null;
  private gl: WebGL2RenderingContext | null = null;
  private program: WebGLProgram | null = null;
  private buffers: WebGLBuffer[] = [];
  private u: Record<string, WebGLUniformLocation | null> = {};
  private word: Wordmark | null = null;
  private shown: { el: Element; picture: () => Picture | null } | null = null; // on the page now
  private swarm: Swarm | null = null;
  private changed = -Infinity; // when the page last changed
  private raf = 0;
  private last = 0;
  // read when a flight begins, not in every frame: asking makes the browser lay out the page
  private screen = { width: 0, height: 0, ratio: 1 };
  private look: { glow: number; ink: Rgb } = { glow: 0, ink: [0, 0, 0] };
  private scrolled = false;
  private resized = false;

  // --- from components/Flight.tsx ------------------------------------------------------------

  /** Called once, when the first page has settled. */
  prepare(canvas: HTMLCanvasElement): void {
    if (this.gl || !moving()) return;
    this.canvas = canvas;
    const gl = canvas.getContext("webgl2", { alpha: true, antialias: false, premultipliedAlpha: true });
    if (!gl) return;
    try {
      this.program = link(gl, VERTEX, FRAGMENT, RECORDED);
    } catch (err) {
      return console.warn("PitWall: pages change without a flight", err);
    }
    this.gl = gl;
    gl.bindVertexArray(gl.createVertexArray());
    this.buffers = [0, 1].map((side) => {
      const buffer = gl.createBuffer()!;
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      [[3, 0], [4, 3]].forEach(([size, offset], i) => {
        gl.enableVertexAttribArray(side * 2 + i);
        gl.vertexAttribPointer(side * 2 + i, size, gl.FLOAT, false, SPOT * 4, offset * 4);
      });
      return buffer;
    });
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    for (const name of ["uCorners", "uWind", "uScreen", "uWay", "uLoose", "uSince", "uRatio", "uLight", "uGlow", "uInk"]) {
      this.u[name] = gl.getUniformLocation(this.program, name);
    }
    window.addEventListener("scroll", () => (this.scrolled = true), { passive: true });
    window.addEventListener("resize", () => (this.resized = true));
    void wordmark(RULE_LINES).then((word) => {
      this.word = word;
      canvas.dataset.ready = "yes";
    });
  }

  /** The page is about to go, and everything on it is still in place. */
  leave(): void {
    if (!this.gl || this.gl.isContextLost() || !moving()) return;
    this.changed = performance.now();
    const now = this.swarm ? this.inFlight() : this.shown && { corner: cornerOf(this.shown.el), picture: this.shown.picture() };
    this.shown = null;
    if (!now?.picture) return;
    const { spots, lines } = now.picture;
    document.documentElement.dataset.flight = "on"; // for the text of the next page, in the styles
    this.start({ from: spots, to: spots, count: spots.length / SPOT, lines }, now.corner, null);
  }

  // --- from the scenes -------------------------------------------------------------------------

  /** This is what the page shows from now on. Returns what takes it back. */
  offer(el: Element, picture: () => Picture | null): () => void {
    const mine = { el, picture };
    this.shown = mine;
    return () => {
      if (this.shown === mine) this.shown = null;
    };
  }

  /** Whether the lines are on their way to the page, so that a scene should open on its finished
   * picture and wait for them. */
  get coming(): boolean {
    if (!this.gl || this.gl.isContextLost() || !moving()) return false;
    return !!this.swarm || (!!this.word && performance.now() - this.changed < FRESH);
  }

  /** The next picture is known: go there. */
  land(el: Element, picture: Picture | null, onArrival: () => void, fade = 0): void {
    const from = this.swarm ? this.waiting() ?? this.inFlight() : this.atHome();
    if (!picture || !from?.picture) {
      if (this.swarm) this.stop();
      return onArrival();
    }
    // the wordmark is in the bar at the top, and the bar covers what is behind the text
    this.canvas!.dataset.over = String(!this.swarm || el.matches(".brand"));
    const since = this.swarm?.goal ? 0 : this.swarm?.since;
    this.start(pair(from.picture, picture), from.corner, { el, corner: cornerOf(el), fade, onArrival }, since);
  }

  // --- in the air --------------------------------------------------------------------------------

  private start(spots: Pair, corner: Corner, goal: Goal | null, since = 0): void {
    const { gl } = this;
    [spots.from, spots.to].forEach((data, side) => {
      gl!.bindBuffer(gl!.ARRAY_BUFFER, this.buffers[side]);
      gl!.bufferData(gl!.ARRAY_BUFFER, data, gl!.STREAM_DRAW);
    });
    const blown = goal ? wind(spots, corner, goal.corner) : ([1, 0, 0, 1] as const);
    this.swarm = { corner, spots, wind: [...blown], goal, way: 0, since, after: 0 };
    this.canvas!.hidden = false;
    this.screen = { width: window.innerWidth, height: window.innerHeight, ratio: Math.min(window.devicePixelRatio || 1, 2) };
    const style = getComputedStyle(this.canvas!); // light or dark
    this.look = { glow: Number(style.getPropertyValue("--scene-glow")), ink: readColor(style, "--scene-ink") };
    this.scrolled = this.resized = false;
    cancelAnimationFrame(this.raf);
    this.last = performance.now();
    this.draw();
    this.raf = requestAnimationFrame(this.frame);
  }

  private frame = (now: number): void => {
    const s = this.swarm;
    if (!s) return;
    // after a stall, such as a scene being set up, go on from here instead of jumping ahead
    const dt = Math.min(0.05, Math.max(0, now - this.last) / 1000);
    this.last = now;
    s.since += dt;
    if (!s.goal) {
      if (s.since > PATIENCE && (s.since > LONGEST || !promised())) this.goHome();
    } else if (s.way < 1) {
      if (this.resized || this.gl!.isContextLost()) return this.cutShort(s.goal); // everything has moved
      s.way = Math.min(1, s.way + dt / SECONDS);
      if (s.way === 1) {
        s.goal.onArrival();
        if (this.swarm !== s) return;
        if (!s.goal.fade) return this.stop();
      }
    } else {
      s.after += dt;
      if (s.after >= s.goal.fade) return this.stop();
    }
    this.draw();
    this.raf = requestAnimationFrame(this.frame);
  };

  private cutShort(goal: Goal): void {
    this.stop();
    goal.onArrival();
  }

  private stop(): void {
    cancelAnimationFrame(this.raf);
    this.swarm = null;
    this.canvas!.hidden = true;
    delete document.documentElement.dataset.flight;
  }

  /** No picture on this page: into the wordmark. */
  private goHome(): void {
    const brand = document.querySelector<HTMLElement>(".brand");
    if (!brand || !this.word) return this.stop();
    const glow = [{ textShadow: "none" }, { textShadow: "0 0 22px var(--accent)" }, { textShadow: "none" }];
    this.land(brand, this.word(brand), () => void brand.animate?.(glow, 900), 0.4);
  }

  private atHome(): { corner: Corner; picture: Picture } | null {
    const brand = document.querySelector<HTMLElement>(".brand");
    return brand && this.word && { corner: cornerOf(brand), picture: this.word(brand) };
  }

  /** Loose, but not on the way yet: the places they came from are still the ones to start from. */
  private waiting(): { corner: Corner; picture: Picture } | null {
    const s = this.swarm!;
    return s.goal ? null : { corner: s.corner, picture: { spots: s.spots.from, lines: s.spots.lines } };
  }

  /** Where the spots are now, when they have to change course on the way. */
  private inFlight(): { corner: Corner; picture: Picture | null } {
    const { count, lines } = this.swarm!.spots;
    this.draw();
    const raw = record(this.gl!, count, () => this.gl!.drawArrays(this.gl!.POINTS, 0, count));
    return { corner: [0, 0], picture: raw && { spots: spotsFrom(raw, this.screen), lines } };
  }

  private draw(): void {
    const [gl, canvas, s, u] = [this.gl!, this.canvas!, this.swarm!, this.u];
    const { width, height, ratio } = this.screen;
    const [w, h] = [Math.round(width * ratio), Math.round(height * ratio)];
    if (canvas.width !== w || canvas.height !== h) [canvas.width, canvas.height] = [w, h];
    if (this.scrolled && s.goal?.el.isConnected) s.goal.corner = cornerOf(s.goal.el); // the picture goes with the page
    this.scrolled = false;
    gl.viewport(0, 0, w, h);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(this.program);
    gl.uniform4f(u.uCorners, ...s.corner, ...(s.goal?.corner ?? s.corner));
    gl.uniform4f(u.uWind, ...s.wind);
    gl.uniform2f(u.uScreen, width, height);
    gl.uniform1f(u.uRatio, ratio);
    gl.uniform1f(u.uGlow, this.look.glow);
    gl.uniform3f(u.uInk, ...this.look.ink);
    gl.uniform1f(u.uSince, s.since);
    gl.uniform1f(u.uLoose, 1 - Math.exp(-s.since * 1.6));
    const drawAt = (way: number, light: number) => {
      gl.uniform1f(u.uWay, way);
      gl.uniform1f(u.uLight, light);
      gl.drawArrays(gl.POINTS, 0, s.spots.count);
    };
    const flying = s.way > 0 && s.way < 1 && s.spots.count < 60_000;
    // the trail comes up and goes out with the speed, so that both ends look like the scenes
    const speed = Math.sin(Math.PI * s.way);
    if (flying) for (let k = TRAIL; k > 0; k--) drawAt(Math.max(0, s.way - k * 0.009), 0.34 * speed * (1 - k / (TRAIL + 1)));
    drawAt(s.way, s.goal?.fade ? 1 - s.after / s.goal.fade : 1);
  }
}

/** Whether this visitor wants things to move at all. */
export function moving(): boolean {
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return false;
  return localStorage.getItem(PAUSED_KEY) !== "1";
}

/** A picture is on its way, or the page itself is: something marked `data-scene` is in view. */
function promised(): boolean {
  return [...document.querySelectorAll("[data-scene]")].some((el) => {
    const { top, bottom, height } = el.getBoundingClientRect();
    return height > 0 && bottom > 0 && top < window.innerHeight;
  });
}

export const air = new Air();

/** For a scene about to show its first picture while `air.coming`: it has drawn it, and stays as it
 * is, unseen, until the lines are there and `go` is called. */
export function arrive(canvas: HTMLElement, picture: Picture | null, go: () => void): void {
  canvas.style.opacity = "0";
  air.land(canvas, picture, () => {
    canvas.style.opacity = "";
    go();
  });
}
