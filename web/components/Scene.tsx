"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type Atlas, labelFor, loadAtlas, regions } from "@/lib/atlas";
import { air, arrive } from "@/lib/flight/flight";
import { entryHref } from "@/lib/regulations";
import { Engine, WIDE, columnWidth } from "@/lib/scene/engine";
import { placeLabels } from "@/lib/scene/labels";
import { readLook } from "@/lib/scene/look";
import { questionAbout } from "@/lib/prepared";
import { PARTS, type PartKey } from "@/lib/scene/parts";
import { pointsOf } from "@/lib/scene/points";
import { Renderer } from "@/lib/scene/renderer";
import { yearLabel } from "@/lib/season";

export interface SceneProps {
  mode: "car" | "map";
  searching: boolean; // a question is out and nothing is found yet
  settled: boolean; // an answer is on screen
  found: string[]; // entry ids the search returned, best first
  cited: string[]; // entry ids the answer cites
  hovered: string | null; // entry id pointed at, here or in the answer
  throttle: number; // changes with every key press in the question box
  show?: PartKey | null; // a part of the car that a link asks for
  onHover: (entryId: string | null) => void;
  onAsk: (question: string) => void;
  onUnavailable: () => void;
}

const MAX_LABELS = 9;
const TOUR: PartKey[] = ["power-unit", "front-wing", "halo", "floor", "rear-wing", "wheels", "gearbox", "suspension", "sidepods", "survival-cell", "fuel", "engine-cover", "electronics", "nose"];
const TOUR_STARTS = 5200;
const TOUR_STEP = 6000;
const PAUSED_KEY = "pitwall:motion-paused";

/** What the mask in the styles lets through while the text stands beside the car. */
const besideText = (x: number) => 0.12 + 0.88 * Math.min(1, Math.max(0, (x - 0.38) / 0.14));

const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

export default function Scene(props: SceneProps) {
  const { mode, searching, settled, found, cited, hovered, throttle, show, onHover, onAsk, onUnavailable } = props;
  const router = useRouter();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const linesRef = useRef<SVGPathElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const labelRefs = useRef(new Map<string, HTMLElement>());
  const nameRefs = useRef<(HTMLElement | null)[]>([]);
  const engineRef = useRef<Engine | null>(null);
  const [atlas, setAtlas] = useState<Atlas | null>(null);
  const [picked, setPicked] = useState<PartKey | null>(null);
  const [pointed, setPointed] = useState<PartKey | null>(null);
  const [tour, setTour] = useState<number | null>(null); // position in TOUR; null when over
  const [paused, setPaused] = useState(false);
  const touring = tour === null ? null : (TOUR[tour] ?? null);
  const part = mode === "car" ? (pointed ?? picked ?? touring) : null;

  const labelled = useMemo(() => {
    if (!atlas || mode !== "map") return [];
    const ids = [...new Set([...cited, ...found])].slice(0, MAX_LABELS);
    if (hovered && !ids.includes(hovered)) ids.unshift(hovered);
    return ids.flatMap((id) => {
      const index = atlas.index.get(id);
      return index === undefined ? [] : [{ id, entry: atlas.entries[index] }];
    });
  }, [atlas, mode, cited, found, hovered]);
  const names = useMemo(() => (atlas ? regions(atlas) : []), [atlas]);
  const namesRef = useRef(names);
  namesRef.current = names;
  const labelledRef = useRef(labelled);
  labelledRef.current = labelled;
  const showRef = useRef(show);
  showRef.current = show;
  const partRef = useRef(part);
  partRef.current = part;
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const told = useRef(false); // the engine knows what the page shows

  // --- set up once, then draw every frame ---------------------------------------------------
  useEffect(() => {
    let raf = 0;
    let gone = false;
    let renderer: Renderer | null = null;
    const cleanups: (() => void)[] = [];
    const canvas = canvasRef.current!;

    void loadAtlas().then((loaded) => {
      if (gone) return;
      const cloud = loaded && pointsOf(loaded);
      renderer = loaded && cloud && Renderer.create(canvas, cloud, loaded.entries.length, PARTS.findIndex((p) => p.key === "power-unit"));
      if (!loaded || !cloud || !renderer) return onUnavailable();
      const engine = new Engine(loaded, cloud);
      engineRef.current = engine;
      engine.still = reducedMotion();
      engine.paused = engine.still || localStorage.getItem(PAUSED_KEY) === "1";
      setPaused(engine.paused);
      setAtlas(loaded);
      if (!engine.paused && !showRef.current) setTour(-1);

      const relook = () => {
        renderer!.setLook(readLook(canvas));
        engine.dirty = true;
      };
      relook();
      const scheme = window.matchMedia("(prefers-color-scheme: dark)");
      scheme.addEventListener("change", relook);
      cleanups.push(() => scheme.removeEventListener("change", relook));

      let last = performance.now();
      let slow = 0;
      let ratio = Math.min(window.devicePixelRatio || 1, 2);
      let [width, height] = [0, 0];
      let opened = false;
      let held = false; // drawn, but the lines are still on their way from the page before
      const picture = () => renderer!.picture(modeRef.current === "car" && width >= WIDE ? besideText : undefined);
      const frame = (now: number) => {
        raf = requestAnimationFrame(frame);
        if (held || !told.current) return void (last = now);
        const dt = Math.min(0.05, (now - last) / 1000);
        // a device that can't keep up gets fewer pixels, not fewer frames
        slow = now - last > 34 ? slow + 1 : Math.max(0, slow - 0.25);
        if (slow > 30 && ratio > 1) {
          ratio = Math.max(1, ratio * 0.7);
          slow = 0;
        }
        last = now;
        const { clientWidth, clientHeight } = canvas;
        const resized = clientWidth !== width || clientHeight !== height;
        [width, height] = [clientWidth, clientHeight];
        if (!width || (engine.still && !engine.dirty && !resized)) return;
        const landing = !opened && air.coming;
        const state = landing ? engine.settle(width, height) : engine.step(dt, width, height);
        renderer!.setEntries(engine.levels(), engine.later);
        renderer!.draw(state, width, height, ratio);
        if (!opened) cleanups.push(air.offer(canvas, picture));
        opened = true;
        if (landing) {
          held = true;
          return arrive(canvas, picture(), () => (held = false));
        }
        overlay(engine, width, height);
      };
      raf = requestAnimationFrame(frame);
    });

    /** Move the HTML labels to their points. */
    function overlay(engine: Engine, width: number, height: number) {
      const wide = width >= WIDE;
      let path = "";
      const card = cardRef.current;
      if (card) {
        const at = partRef.current && engine.partOnScreen(partRef.current);
        card.style.opacity = String(at ? engine.labels.car : 0);
        if (at) {
          let edge: [number, number];
          if (wide) {
            const left = Math.min(width - card.offsetWidth - 32, Math.max(width * 0.42, at[0] + 24));
            const top = Math.max(72, Math.min(at[1] - card.offsetHeight - 120, height * 0.13));
            card.style.transform = `translate(${left}px, ${top}px)`;
            edge = [Math.max(left, Math.min(at[0], left + card.offsetWidth)), top + card.offsetHeight];
          } else {
            card.style.transform = ""; // the stylesheet places it; the window may have been wider before
            const box = card.getBoundingClientRect();
            edge = [Math.min(box.right - 24, Math.max(box.left + 24, at[0])), box.top];
          }
          if (engine.labels.car > 0.5) path = `M${at[0]} ${at[1]}L${edge[0]} ${edge[1]}`;
        }
      }
      const shown = labelledRef.current.flatMap(({ id, entry: { position } }) => {
        const el = labelRefs.current.get(id);
        const at = engine.mapOnScreen(position);
        return el && at ? [{ el, x: at[0], y: at[1], width: el.offsetWidth, height: el.offsetHeight }] : [];
      });
      const left = wide ? columnWidth(width) + 24 : 12;
      const taken: { x: number; y: number; width: number; height: number }[] = [];
      if (shown.length) {
        // on a narrow screen the question and its progress are above the map
        const bounds = { left, right: width - 12, top: wide ? 76 : 270, bottom: height - (wide ? 70 : 150) };
        const places = placeLabels(shown, bounds, wide ? 48 : 20);
        shown.forEach(({ el, x, y, width: w, height: h }, i) => {
          const [lx, ly] = places[i];
          el.style.transform = `translate(${lx}px, ${ly}px)`;
          el.style.opacity = String(engine.labels.map);
          taken.push({ x: lx, y: ly, width: w, height: h });
          if (engine.labels.map > 0.5) path += `M${x} ${y}L${lx > x ? lx : lx + w} ${ly + h / 2}`;
        });
      }
      // region names give way to article labels, and to each other
      namesRef.current.forEach(({ centre }, i) => {
        const el = nameRefs.current[i];
        const at = el && engine.labels.map > 0 && engine.mapOnScreen(centre);
        if (!el || !at) return void (el && (el.style.opacity = "0"));
        const box = { x: at[0] - el.offsetWidth / 2, y: at[1] - el.offsetHeight / 2, width: el.offsetWidth, height: el.offsetHeight };
        const free =
          box.x > left && box.x + box.width < width - 16 && box.y > 70 && box.y + box.height < height - 60 &&
          taken.every((t) => box.x > t.x + t.width + 8 || t.x > box.x + box.width + 8 || box.y > t.y + t.height + 4 || t.y > box.y + box.height + 4);
        if (free) taken.push(box);
        el.style.transform = `translate(${box.x}px, ${box.y}px)`;
        el.style.opacity = String(free ? engine.labels.map : 0);
      });
      linesRef.current?.setAttribute("d", path);
    }

    return () => {
      gone = true;
      cancelAnimationFrame(raf);
      cleanups.forEach((f) => f());
      renderer?.dispose();
      engineRef.current = null;
    };
  }, []);

  // --- tell the engine what the page is doing ------------------------------------------------
  useEffect(() => engineRef.current?.setMode(mode), [mode, atlas]);
  useEffect(() => engineRef.current?.setProgress({ searching, settled }), [searching, settled, atlas]);
  useEffect(() => engineRef.current?.setHits(found, cited), [found, cited, atlas]);
  useEffect(() => engineRef.current?.hoverEntry(mode === "map" ? hovered : null), [hovered, mode, atlas]);
  useEffect(() => {
    if (!throttle) return;
    engineRef.current?.throttle();
    setTour(null);
  }, [throttle]);
  // the camera turns to a part that was picked or toured, not to one merely pointed at
  const looked = picked ?? touring;
  useEffect(() => engineRef.current?.setPart(looked, true), [looked, atlas]);
  useEffect(() => engineRef.current?.setPart(part, false), [part, atlas]);
  useEffect(() => void (told.current = !!atlas), [atlas]);

  // Until someone takes over, the car introduces its parts one by one.
  useEffect(() => {
    if (tour === null || pointed || mode !== "car") return;
    const next = setTimeout(() => setTour((t) => (t === null ? t : (t + 1) % TOUR.length)), tour < 0 ? TOUR_STARTS : TOUR_STEP);
    return () => clearTimeout(next);
  }, [tour, pointed, mode]);
  useEffect(() => {
    if (mode === "map") {
      setTour(null);
      setPicked(null);
      setPointed(null);
    }
  }, [mode]);

  useEffect(() => {
    if (!show) return;
    setTour(null);
    setPicked(show);
  }, [show]);

  const pick = useCallback((key: PartKey | null) => {
    setTour(null);
    setPicked((p) => (p === key ? null : key));
  }, []);

  // --- pointer: drag to turn, point to light up, click to open --------------------------------
  const press = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  function hover(e: React.PointerEvent) {
    if (e.pointerType !== "mouse") return;
    const hit = engineRef.current?.pick(e.clientX, e.clientY) ?? null;
    canvasRef.current!.style.cursor = hit ? "pointer" : "";
    const nextPart = hit && "part" in hit ? hit.part : null;
    setPointed(nextPart);
    if (mode === "map") onHover(hit && "entry" in hit && atlas ? atlas.entries[hit.entry].id : null);
  }

  function togglePause() {
    const next = !paused;
    setPaused(next);
    if (next) setTour(null);
    localStorage.setItem(PAUSED_KEY, next ? "1" : "0");
    const engine = engineRef.current;
    if (engine) {
      engine.paused = next;
      engine.dirty = true;
    }
  }

  const info = part && PARTS.find((p) => p.key === part);
  const rules = part && atlas?.parts.get(part);

  return (
    <section className={`scene scene-${mode}${settled ? " settled" : ""}`} aria-label={mode === "car" ? "The car" : "The map of the rules"} data-scene>
      <canvas
        ref={canvasRef}
        aria-hidden="true"
        onPointerDown={(e) => {
          press.current = { x: e.clientX, y: e.clientY, moved: false };
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          const p = press.current;
          if (!p) return hover(e);
          if (!p.moved && Math.hypot(e.clientX - p.x, e.clientY - p.y) < 5) return;
          p.moved = true;
          setTour(null);
          engineRef.current?.drag(e.clientX - p.x, e.clientY - p.y);
          p.x = e.clientX;
          p.y = e.clientY;
        }}
        onPointerUp={(e) => {
          const p = press.current;
          press.current = null;
          if (!p || p.moved) return;
          const hit = engineRef.current?.pick(e.clientX, e.clientY) ?? null;
          if (hit && "entry" in hit && atlas) router.push(entryHref(atlas.entries[hit.entry].id));
          else pick(hit && "part" in hit ? hit.part : null);
        }}
        onPointerCancel={() => (press.current = null)}
        onPointerLeave={() => {
          setPointed(null);
          if (mode === "map") onHover(null);
        }}
      />
      <svg className="leaders" aria-hidden="true">
        <path ref={linesRef} />
      </svg>

      {info && rules && (
        <div ref={cardRef} className="part-card">
          <p className="part-name">{info.label}</p>
          <p className="part-size">{rules.lines.toLocaleString("en")} lines of rules</p>
          <button type="button" className="part-ask" onClick={() => onAsk(questionAbout(info.key))}>
            {questionAbout(info.key)}
          </button>
          <Link href={entryHref(rules.first)}>Read these rules</Link>
        </div>
      )}

      {mode === "map" && (
        <div className="regions" aria-hidden="true">
          {names.map(({ name }, i) => (
            <span key={name} ref={(el) => void (nameRefs.current[i] = el)}>
              {name}
            </span>
          ))}
        </div>
      )}

      {labelled.length > 0 && (
        <ul className="stars" aria-label="Articles on the map">
          {labelled.map(({ id, entry }) => {
            const { name, year, title } = labelFor(entry);
            return (
            <li
              key={id}
              ref={(el) => {
                if (el) labelRefs.current.set(id, el);
                else labelRefs.current.delete(id);
              }}
              className={[cited.includes(id) ? "cited" : "", hovered === id ? "hovered" : ""].join(" ")}
              onPointerEnter={() => onHover(id)}
              onPointerLeave={() => onHover(null)}
            >
              <Link href={entryHref(id)}>
                <span className="article-id">{name}</span>
                {year && <span className="star-year">{yearLabel(year).toLowerCase()}</span>}
                {title && <span className="star-title">{title}</span>}
              </Link>
            </li>
            );
          })}
        </ul>
      )}

      {atlas && (
        <div className="scene-bar">
          {mode === "car" ? (
            <ul className="parts" aria-label="Parts of the car">
              {PARTS.map(({ key, label }) => {
                const lines = atlas.parts.get(key)?.lines ?? 0;
                return (
                  <li key={key}>
                    <button
                      type="button"
                      aria-pressed={picked === key}
                      className={part === key ? "lit" : ""}
                      onClick={() => pick(key)}
                    >
                      <span className="name">{label}</span>
                      <span className="lines">{lines.toLocaleString("en")} lines</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="map-note">
              All {atlas.entries.length.toLocaleString("en")} articles and definitions, placed by meaning.
              {found.length > 0 && ` Read ${found.length}`}
              {found.length > 0 && cited.length > 0 && `, cited ${cited.length}`}
              {found.length > 0 && "."}
            </p>
          )}
          <button type="button" className="motion" aria-pressed={paused} onClick={togglePause}>
            {paused ? "Play motion" : "Pause motion"}
          </button>
        </div>
      )}
    </section>
  );
}
