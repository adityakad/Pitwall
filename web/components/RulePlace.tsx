"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { type Atlas, labelFor, loadAtlas } from "@/lib/atlas";
import { entryHref } from "@/lib/regulations";
import type { Place } from "@/lib/related";
import { Engine } from "@/lib/scene/engine";
import { placeLabels } from "@/lib/scene/labels";
import { readLook } from "@/lib/scene/look";
import { buildPoints } from "@/lib/scene/points";
import { Renderer } from "@/lib/scene/renderer";

const NO_PART = 99;

/** Where a rule belongs: its part of the car, and its place on the map among the rules closest
 * to it. The same scene as the front page, small and without the show. */
export function RulePlace({ id, place, closest }: { id: string; place: Place; closest: string[] }) {
  const router = useRouter();
  const [view, setView] = useState<"car" | "map">(place.onCar ? "car" : "map");
  const [atlas, setAtlas] = useState<Atlas | null>(null);
  const [failed, setFailed] = useState(false);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const labelRefs = useRef<(HTMLElement | null)[]>([]);
  const engineRef = useRef<Engine | null>(null);
  const shown = [id, ...closest];
  const start = useRef({ view, shown, part: place.part });

  useEffect(() => {
    let raf = 0;
    let gone = false;
    let renderer: Renderer | null = null;
    const canvas = canvasRef.current!;
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    let relook = () => {};

    async function begin() {
      const loaded = await loadAtlas();
      if (gone) return;
      const cloud = loaded && buildPoints(loaded);
      // no glowing engine here: red marks the part the rule is about, and nothing else
      renderer = cloud && Renderer.create(canvas, cloud, loaded.entries.length, NO_PART);
      if (!loaded || !cloud || !renderer) return setFailed(true);
      const engine = new Engine(loaded, cloud);
      const { view, shown, part } = start.current;
      engine.compact = true;
      engine.paused = true; // it moves when asked to, not by itself
      engine.setMode(view);
      engine.setPart(part, true);
      engine.setHits(shown.slice(1), shown.slice(0, 1));
      engineRef.current = engine;
      setAtlas(loaded);
      relook = () => {
        renderer!.setLook(readLook(canvas));
        engine.dirty = true;
      };
      relook();
      scheme.addEventListener("change", relook);

      // open on the finished picture; only changes of view are animated
      const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      engine.still = true;
      let last = performance.now();
      let awake = 0; // seconds left to draw: nothing moves once the camera has settled
      let [width, height] = [0, 0];
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      const frame = (now: number) => {
        raf = requestAnimationFrame(frame);
        const dt = Math.min(0.05, (now - last) / 1000);
        last = now;
        const { clientWidth, clientHeight } = canvas;
        if (engine.dirty || clientWidth !== width || clientHeight !== height) awake = 4;
        [width, height] = [clientWidth, clientHeight];
        if (!width || (awake -= dt) < 0) return;
        const state = engine.step(dt, width, height);
        engine.still = still;
        renderer!.setEntries(engine.levels());
        renderer!.draw(state, width, height, ratio);
        label(engine, loaded, width, height);
      };
      raf = requestAnimationFrame(frame);
    }

    function label(engine: Engine, atlas: Atlas, width: number, height: number) {
      const points = start.current.shown.flatMap((entry, i) => {
        const el = labelRefs.current[i];
        const at = atlas.index.get(entry);
        const place = at !== undefined && engine.mapOnScreen(atlas.entries[at].position);
        return el && place ? [{ el, x: place[0], y: place[1], width: el.offsetWidth, height: el.offsetHeight }] : [];
      });
      placeLabels(points, { left: 6, right: width - 6, top: 6, bottom: height - 6 }, 8, 3).forEach(([x, y], i) => {
        points[i].el.style.transform = `translate(${x}px, ${y}px)`;
        points[i].el.style.opacity = String(engine.labels.map);
      });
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
      renderer?.dispose();
      engineRef.current = null;
    };
  }, []);

  function look(next: "car" | "map") {
    setView(next);
    engineRef.current?.setMode(next);
    if (next === "car") engineRef.current?.setPart(place.part, true);
  }

  const press = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  if (failed) return null; // no WebGL: the list of closest rules says it in words

  return (
    <section className={`place place-${view}`}>
      <div className="place-view">
        <canvas
          ref={canvasRef}
          aria-hidden="true"
          onPointerDown={(e) => {
            press.current = { x: e.clientX, y: e.clientY, moved: false };
            e.currentTarget.setPointerCapture(e.pointerId);
          }}
          onPointerMove={(e) => {
            const p = press.current;
            if (!p || (!p.moved && Math.hypot(e.clientX - p.x, e.clientY - p.y) < 5)) return;
            engineRef.current?.drag(e.clientX - p.x, e.clientY - p.y);
            press.current = { x: e.clientX, y: e.clientY, moved: true };
          }}
          onPointerUp={(e) => {
            const p = press.current;
            press.current = null;
            if (!p || p.moved || !atlas) return;
            const box = e.currentTarget.getBoundingClientRect();
            const hit = engineRef.current?.pick(e.clientX - box.left, e.clientY - box.top);
            if (hit && "entry" in hit) router.push(entryHref(atlas.entries[hit.entry].id));
          }}
          onPointerCancel={() => (press.current = null)}
        />
        {atlas && view === "map" && (
          <div className="place-labels" aria-hidden="true">
            {shown.map((entry, i) => {
              const at = atlas.index.get(entry);
              return (
                <span key={entry} ref={(el) => void (labelRefs.current[i] = el)} className={i ? undefined : "here"}>
                  {at === undefined ? "" : labelFor(atlas.entries[at]).name}
                </span>
              );
            })}
          </div>
        )}
      </div>
      <p className="place-note">
        {view === "car" ? (
          place.part ? (
            <>
              <strong>{place.label}</strong>: one of {place.rules} rules for this part.{" "}
              <Link href={`/?part=${place.part}`}>See the whole car</Link>
            </>
          ) : (
            <>
              <strong>{place.label}</strong>: not about one part of it.
            </>
          )
        ) : (
          "Its place on the map of the rulebook, where rules about similar things sit together."
        )}
      </p>
      {place.onCar && (
        <div className="place-switch" role="group" aria-label="Show this rule on">
          <button type="button" aria-pressed={view === "car"} onClick={() => look("car")}>
            Car
          </button>
          <button type="button" aria-pressed={view === "map"} onClick={() => look("map")}>
            Map
          </button>
        </div>
      )}
    </section>
  );
}
