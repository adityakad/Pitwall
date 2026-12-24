"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { type Atlas, labelFor } from "@/lib/atlas";
import { entryHref } from "@/lib/regulations";
import type { Place } from "@/lib/related";
import type { Engine } from "@/lib/scene/engine";
import { placeLabels } from "@/lib/scene/labels";
import { type Press, dragAndPick, startSmallScene } from "@/lib/scene/small";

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
    const stop = startSmallScene(canvasRef.current!, {
      setup(engine) {
        const { view, shown, part } = start.current;
        engine.setMode(view);
        engine.setPart(part, true);
        engine.setHits(shown.slice(1), shown.slice(0, 1));
      },
      onReady(engine, loaded) {
        engineRef.current = engine;
        setAtlas(loaded);
      },
      onFrame: label,
      onFail: () => setFailed(true),
    });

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

    return () => {
      stop();
      engineRef.current = null;
    };
  }, []);

  function look(next: "car" | "map") {
    setView(next);
    engineRef.current?.setMode(next);
    if (next === "car") engineRef.current?.setPart(place.part, true);
  }

  const press = useRef<Press | null>(null);
  if (failed) return null; // no WebGL: the list of closest rules says it in words

  return (
    <section className={`place place-${view}`}>
      <div className="place-view" data-scene>
        <canvas
          ref={canvasRef}
          aria-hidden="true"
          {...dragAndPick(press, engineRef, (hit) => {
            if (atlas && hit && "entry" in hit) router.push(entryHref(atlas.entries[hit.entry].id));
          })}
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
              <strong>{place.label}</strong>: {place.rules} rules are about this part.{" "}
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
      {view === "car" && place.boxes.length > 0 && (
        <p className="place-note">
          {place.boxes.length > 1 ? "The boxes its parts have to fit in" : "The box it has to fit in"}:{" "}
          {place.boxes.map(({ name, href }, i) => (
            <span key={href}>
              {i > 0 && ", "}
              <Link href={href}>{name}</Link>
            </span>
          ))}
        </p>
      )}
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
