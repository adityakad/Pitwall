// The scene as a picture beside a text: drawn when it comes into view, and only while something
// in it moves. The front page runs its own loop (components/Scene.tsx).

import { type Atlas, loadAtlas } from "../atlas";
import { air, arrive } from "../flight/flight";
import { Engine } from "./engine";
import { readLook } from "./look";
import { pointsOf } from "./points";
import { type Frame, type Look, Renderer } from "./renderer";

const NO_PART = 99; // no glowing engine: colour marks what the page is about, and nothing else

/** Something drawn over the points, on the same canvas. */
export interface Layer {
  setLook(look: Look, canvas: HTMLCanvasElement): void;
  /** Moves on by `dt` seconds, and says whether it is still moving. */
  advance(dt: number, still: boolean): boolean;
  /** The car came from another page, and is whole. */
  landed?(): void;
  draw(view: Float32Array, frame: Frame, width: number, height: number, ratio: number): void;
}

export interface SmallScene {
  setup: (engine: Engine) => void; // what the picture opens on
  onReady: (engine: Engine, atlas: Atlas) => void; // drawn: from here on, changes are animated
  layer?: (gl: WebGL2RenderingContext, engine: Engine) => Promise<Layer | null>;
  opening?: boolean; // begin with the map gathering into the car, not on the finished picture
  onFrame?: (engine: Engine, atlas: Atlas, width: number, height: number) => void;
  onFail: () => void;
}

/** Starts when the canvas comes near the screen. Returns what stops it. */
export function startSmallScene(canvas: HTMLCanvasElement, options: SmallScene): () => void {
  let raf = 0;
  let gone = false;
  let renderer: Renderer | null = null;
  let relook = () => {};
  let withdraw = () => {};
  const scheme = window.matchMedia("(prefers-color-scheme: dark)");

  async function begin() {
    const atlas = await loadAtlas();
    if (gone) return;
    const cloud = atlas && pointsOf(atlas);
    renderer = cloud && Renderer.create(canvas, cloud, atlas.entries.length, NO_PART);
    if (!atlas || !cloud || !renderer) return options.onFail();
    const engine = new Engine(atlas, cloud);
    engine.compact = true;
    engine.paused = true; // it moves when asked to, not by itself
    options.setup(engine);
    const layer = options.layer && (await options.layer(renderer.gl, engine));
    if (gone) return;
    if (options.layer && !layer) return options.onFail();
    relook = () => {
      const look = readLook(canvas);
      renderer!.setLook(look);
      layer?.setLook(look, canvas);
      engine.dirty = true;
    };
    relook();
    scheme.addEventListener("change", relook);

    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    engine.still = still || !options.opening; // open on the finished picture
    let ready = false;
    let held = false; // drawn, but the lines are still on their way from the page before
    let last = performance.now();
    let awake = 0; // seconds left to draw: nothing moves once the camera has settled
    let [width, height] = [0, 0];
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      if (held) return;
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      const { clientWidth, clientHeight } = canvas;
      if (engine.dirty || clientWidth !== width || clientHeight !== height) awake = 4;
      [width, height] = [clientWidth, clientHeight];
      if (layer?.advance(dt, still)) awake = Math.max(awake, 0.5);
      if (!width || (awake -= dt) < 0) return;
      const landing = !ready && air.coming;
      const state = landing ? engine.settle(width, height) : engine.step(dt, width, height);
      engine.still = still;
      renderer!.setEntries(engine.levels(), engine.later);
      const view = renderer!.draw(state, width, height, ratio);
      layer?.draw(view, state, width, height, ratio);
      if (!ready) withdraw = air.offer(canvas, () => renderer!.picture());
      if (landing) {
        held = true;
        ready = true;
        return arrive(canvas, renderer!.picture(), () => {
          held = false;
          awake = 4;
          layer?.landed?.();
          options.onReady(engine, atlas);
        });
      }
      options.onFrame?.(engine, atlas, width, height);
      if (!ready) options.onReady(engine, atlas);
      ready = true;
    };
    raf = requestAnimationFrame(frame);
  }

  // below the text on a phone: load it when it comes near
  const watcher = new IntersectionObserver(
    ([seen]) => {
      if (!seen.isIntersecting) return;
      watcher.disconnect();
      void begin();
    },
    { rootMargin: "200px" },
  );
  watcher.observe(canvas);
  return () => {
    gone = true;
    watcher.disconnect();
    cancelAnimationFrame(raf);
    scheme.removeEventListener("change", relook);
    withdraw();
    renderer?.dispose();
  };
}

export interface Press {
  x: number;
  y: number;
  moved: boolean;
}

/** Drag to turn it, press to pick what is there. */
export function dragAndPick(
  press: { current: Press | null },
  engine: { current: Engine | null },
  onPick: (hit: ReturnType<Engine["pick"]>, x: number, y: number) => void,
) {
  return {
    onPointerDown(e: React.PointerEvent<HTMLCanvasElement>) {
      press.current = { x: e.clientX, y: e.clientY, moved: false };
      e.currentTarget.setPointerCapture(e.pointerId);
    },
    onPointerMove(e: React.PointerEvent<HTMLCanvasElement>) {
      const p = press.current;
      if (!p || (!p.moved && Math.hypot(e.clientX - p.x, e.clientY - p.y) < 5)) return;
      engine.current?.drag(e.clientX - p.x, e.clientY - p.y);
      press.current = { x: e.clientX, y: e.clientY, moved: true };
    },
    onPointerUp(e: React.PointerEvent<HTMLCanvasElement>) {
      const p = press.current;
      press.current = null;
      if (!p || p.moved) return;
      const box = e.currentTarget.getBoundingClientRect();
      const [x, y] = [e.clientX - box.left, e.clientY - box.top];
      onPick(engine.current?.pick(x, y) ?? null, x, y);
    },
    onPointerCancel: () => void (press.current = null),
  };
}
