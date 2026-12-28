"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { type BoxSummary, type CarFile, type CarNumbers as Numbers, type Measure, byPart, carHref, loadCar, mm, sizeOf, slugOf } from "@/lib/car";
import { entryHref } from "@/lib/regulations";
import type { Engine } from "@/lib/scene/engine";
import { Garage, type View } from "@/lib/scene/garage";
import { Glass } from "@/lib/scene/glass";
import { placeLabels } from "@/lib/scene/labels";
import { readColor } from "@/lib/scene/look";
import { type Press, dragAndPick, startSmallScene } from "@/lib/scene/small";
import { SEASON } from "@/lib/season";

const BESIDE = 960; // px: from here the text stands beside the car

interface Props {
  numbers: Numbers;
  start: { season: number; view: View; box: string | null };
}

/** The car with its measurements, and the boxes the rules make it fit in. Every number and every
 * box is also in the text beside it; without WebGL, the text is all there is. */
export function CarNumbers({ numbers, start }: Props) {
  const seasons = Object.keys(numbers).map(Number);
  const first = seasons[0];
  const [season, setSeason] = useState(start.season);
  const [was, setWas] = useState(start.season); // the season before the switch was pressed
  const [view, setView] = useState<View>(start.view);
  const [picked, setPicked] = useState<string | null>(start.box);
  const [hovered, setHovered] = useState<string | null>(null);
  const [step, setStep] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [file, setFile] = useState<CarFile | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const engineRef = useRef<Engine | null>(null);
  const garageRef = useRef<Garage | null>(null);
  const labelRefs = useRef(new Map<string, HTMLElement>());
  const press = useRef<Press | null>(null);
  const opening = useRef(start);

  const { boxes, measures, appendix } = numbers[season];
  const box = view === "boxes" ? boxes.find((b) => b.code === picked) : undefined;

  useEffect(() => {
    const canvas = canvasRef.current!;
    const { season, view, box } = opening.current;
    const stop = startSmallScene(canvas, {
      opening: !box,
      setup: () => {},
      async layer(gl, engine) {
        const file = await loadCar();
        if (!file) return null;
        const garage = new Garage(file, season, !box);
        garage.setView(view);
        garage.pick(box);
        garageRef.current = garage;
        aim(engine, garage);
        setFile(file);
        const glass = new Glass(gl, garage.pictures, garage.extents);
        return {
          setLook: (look, el) => glass.setLook(look, readColor(getComputedStyle(el), "--scene-blue")),
          advance(dt, still) {
            garage.still = still;
            engine.bright = garage.step !== null ? 0.28 : garage.view === "boxes" && garage.picked ? 0.6 : 1;
            engine.aside = canvas.clientWidth >= BESIDE ? (panelRef.current?.offsetWidth ?? 0) / canvas.clientWidth : 0;
            return garage.advance(dt, (next) => {
              setStep(next);
              setPlaying(garage.playing);
            });
          },
          landed: () => garage.gathered(),
          draw: (matrix, frame, width, height, ratio) => glass.draw(garage.drawn(), matrix, frame, width, height, ratio),
        };
      },
      onReady(engine) {
        engineRef.current = engine;
        setReady(true);
      },
      onFrame: (engine, _, width, height) => hang(engine, garageRef.current!, width, height),
      onFail: () => setFailed(true),
    });

    /** Labels follow what they name. */
    function hang(engine: Engine, garage: Garage, width: number, height: number) {
      const shown = [...labelRefs.current].flatMap(([key, el]) => {
        const at = garage.anchor(key);
        el.style.opacity = String(at ? garage.level(key) * engine.labels.car : 0);
        if (!at) return [];
        const [x, y] = engine.project(at);
        return [{ el, x, y, width: el.offsetWidth, height: el.offsetHeight }];
      });
      const left = engine.aside * width;
      placeLabels(shown, { left: left + 8, right: width - 8, top: 72, bottom: height - 10 }, 8, 4).forEach(([x, y], i) => {
        shown[i].el.style.transform = `translate(${x}px, ${y}px)`;
      });
    }

    return () => {
      stop();
      engineRef.current = garageRef.current = null;
    };
  }, []);

  // what the text shows, the picture shows
  useEffect(() => {
    const [engine, garage] = [engineRef.current, garageRef.current];
    if (!ready || !engine || !garage) return;
    garage.setSeason(season);
    if (garage.view !== view) garage.setView(view);
    if (garage.picked !== picked) {
      garage.pick(picked);
      aim(engine, garage);
    }
    garage.hovered = hovered;
    engine.dirty = true;
  }, [ready, season, view, picked, hovered]);

  // a box picked in the picture, or far down the list: bring its text into view
  const topRef = useRef<HTMLDivElement>(null);
  const shownOnce = useRef(false);
  useEffect(() => {
    if (shownOnce.current) topRef.current?.scrollIntoView({ block: "nearest" });
    shownOnce.current = true;
  }, [box?.code]);

  // the address follows, so that a box can be sent to someone
  useEffect(() => {
    const href = carHref({ season, view, box: box && slugOf(box) });
    if (href !== window.location.pathname + window.location.search) window.history.replaceState(null, "", href);
  }, [season, view, box]);

  function show(next: View, code: string | null = null) {
    setView(next);
    setPicked(code);
    setHovered(null);
    setStep(null);
    setPlaying(false);
  }

  function turnTo(year: number) {
    setWas(season);
    setSeason(year);
    setStep(null);
    setPlaying(false);
    if (view === "boxes" && !numbers[year].boxes.some((b) => b.code === picked)) setPicked(null);
  }

  /** A step of the picked box; null: the finished box. */
  function build(next: number | null, play = false) {
    const [engine, garage] = [engineRef.current, garageRef.current];
    if (!engine || !garage) return;
    const before = garage.step;
    garage.build(next, play);
    if ((before === null) !== (next === null)) aim(engine, garage); // from the box to all its steps
    engine.dirty = true;
    setStep(next);
    setPlaying(play);
  }

  const under = (x: number, y: number) => garageRef.current?.at(x, y, (p) => engineRef.current!.project(p)) ?? null;
  const drag = dragAndPick(press, engineRef, (_, x, y) => {
    const hit = under(x, y);
    if (hit || view === "boxes") show("boxes", hit === picked ? null : hit);
  });
  const steps = file && box ? file.seasons[season].boxes.find((b) => b.code === box.code)?.steps : undefined;
  const point = (key: string) => ({
    onPointerEnter: () => setHovered(key),
    onPointerLeave: () => setHovered(null),
    onFocus: () => setHovered(key),
    onBlur: () => setHovered(null),
  });
  const named = useMemo(() => boxes.find((b) => b.code === (hovered ?? picked)), [boxes, hovered, picked]);

  return (
    <div className={`car-stage${failed ? " car-flat" : ""}`}>
      {!failed && (
        <div className="car-picture" data-scene>
          <canvas
            ref={canvasRef}
            aria-hidden="true"
            {...drag}
            onPointerMove={(e) => {
              drag.onPointerMove(e);
              if (press.current || e.pointerType !== "mouse" || view !== "boxes" || step !== null) return;
              const place = e.currentTarget.getBoundingClientRect();
              setHovered(under(e.clientX - place.left, e.clientY - place.top));
            }}
            onPointerLeave={() => setHovered(null)}
          />
          <div className="car-labels" aria-hidden="true">
            {ready &&
              view === "sizes" &&
              measures
                .filter((m) => m.line)
                .map((m) => (
                  <span key={m.key} ref={(el) => void (el ? labelRefs.current.set(m.key, el) : labelRefs.current.delete(m.key))} className={labelClass(m, changed(m), picked === m.key)}>
                    <small>{m.label}</small> {mm(m.value)}
                  </span>
                ))}
            {ready && view === "boxes" && named && step === null && (
              <span key={named.code} ref={(el) => void (el ? labelRefs.current.set(named.code, el) : labelRefs.current.delete(named.code))} className="name">
                {named.name}
              </span>
            )}
          </div>
        </div>
      )}

      <div className="car-panel" ref={panelRef}>
        <h1>The car in numbers</h1>
        <p className="lede">
          The rules describe {boxes.length} boxes, and most parts of the car have to fit inside one. PitWall read the FIA&apos;s instructions and built
          them all.
        </p>
        <div className="car-switches">
          <div className="place-switch" role="group" aria-label="Season">
            {seasons.map((year) => (
              <button key={year} type="button" aria-pressed={year === season} onClick={() => turnTo(year)}>
                {year}
              </button>
            ))}
          </div>
          <div className="place-switch" role="group" aria-label="Show">
            <button type="button" aria-pressed={view === "sizes"} onClick={() => show("sizes")}>
              Sizes
            </button>
            <button type="button" aria-pressed={view === "boxes"} onClick={() => show("boxes")}>
              Boxes
            </button>
          </div>
        </div>
        {season !== first && (
          <p className="car-later">
            <strong>Amber</strong> is what {season > SEASON ? "changes" : "changed"} in {season}.
            {!failed && view === "boxes" && " The thin outline is how it was. The car in the picture was drawn for 2026, and its floor no longer fits."}
          </p>
        )}

        <div ref={topRef} className="car-top" />
        {view === "sizes" ? (
          <ul className="car-measures" aria-label="Sizes and masses">
            {measures.map((m, i) => (
              <li key={m.key} className={picked === m.key ? "picked" : undefined} {...point(m.key)}>
                <button type="button" aria-expanded={picked === m.key} disabled={!m.note && !m.line} onClick={() => show("sizes", picked === m.key ? null : m.key)}>
                  <span>{m.label}</span>
                  <Value measure={m} before={valueIn(was, m.key)} row={i} changed={changed(m)} key={`${season}:${m.key}`} />
                </button>
                <p>
                  {m.limit === "the boxes" ? "from the boxes" : m.limit} · <Link href={entryHref(m.rule)}>{m.article.replace(/^(?=C)/, "Art. ")}</Link>
                </p>
                {picked === m.key && m.note && <p className="note">{m.note}</p>}
              </li>
            ))}
          </ul>
        ) : box ? (
          <section className="car-box" aria-label={box.name}>
            <button type="button" className="back" onClick={() => show("boxes")}>
              ← All {boxes.length} boxes
            </button>
            <h2>{box.name}</h2>
            <p className="size">{sizeOf(box)}</p>
            <p>
              Length, width and height. {box.twin ? `There is one on each side of the car, of ${mm(box.litres)} litres.` : `It holds ${mm(box.litres)} litres.`}
              {box.open && " One end is cut by a surface that exists only as a CAD file; it is drawn without that cut, so a little too long."}
            </p>
            {box.moved.length > 0 && (
              <ul className="moved" aria-label={`What changes in ${season}`}>
                {box.moved.map((change) => (
                  <li key={change}>{change}</li>
                ))}
              </ul>
            )}
            <Articles label="What has to fit in it" articles={box.rules} />
            <Articles label={box.rules.length ? "Also named in" : "Named in"} articles={box.named} />
            {ready && steps && !failed && (
              <div className="car-build">
                {step === null ? (
                  <button type="button" className="go" onClick={() => build(0, true)}>
                    Build it, step by step
                  </button>
                ) : (
                  <>
                    <p className="count">
                      Step {step + 1} of {steps.length}
                    </p>
                    <progress max={steps.length} value={step + 1} aria-hidden="true" />
                    <p className="what" aria-live={playing ? "off" : "polite"}>
                      {steps[step].text}
                    </p>
                    <div className="keys">
                      <button type="button" disabled={step === 0} onClick={() => build(step - 1)}>
                        Back
                      </button>
                      <button type="button" onClick={() => build(playing ? step : step === steps.length - 1 ? 0 : step + 1, !playing)}>
                        {playing ? "Pause" : "Play"}
                      </button>
                      <button type="button" onClick={() => build(step === steps.length - 1 ? null : step + 1)}>
                        {step === steps.length - 1 ? "Done" : "Next"}
                      </button>
                    </div>
                  </>
                )}
                <p className="source">
                  The FIA&apos;s own words are in <Link href={entryHref(appendix)}>Appendix C2</Link>, section {box.section}.
                </p>
              </div>
            )}
          </section>
        ) : (
          <BoxList boxes={boxes} point={point} onPick={(code) => show("boxes", code)} season={season} />
        )}
      </div>
    </div>
  );

  function valueIn(year: number, key: string) {
    return numbers[year].measures.find((m) => m.key === key)?.value;
  }

  function changed({ key, value }: Measure) {
    return season !== first && valueIn(first, key) !== value;
  }
}

/** Where there is little room, only the car's own sizes are named, and the one that was picked. */
const labelClass = (m: Measure, changed: boolean, picked: boolean) =>
  [changed && "later", picked ? "picked" : !["length", "wheelbase", "width", "height"].includes(m.key) && "minor"].filter(Boolean).join(" ") || undefined;

function Value({ measure: { value, unit }, before, row, changed }: { measure: Measure; before?: number; row: number; changed: boolean }) {
  return (
    <span className={`value${changed ? " later" : ""}`}>
      {before !== undefined && before !== value ? (
        <span className="flip" style={{ "--row": row / 3 } as React.CSSProperties}>
          <span aria-hidden="true">{mm(before)}</span>
          <strong>{mm(value)}</strong>
        </span>
      ) : (
        <strong>{mm(value)}</strong>
      )}{" "}
      {unit}
    </span>
  );
}

interface ListProps {
  boxes: BoxSummary[];
  season: number;
  onPick: (code: string) => void;
  point: (key: string) => React.HTMLAttributes<HTMLElement>;
}

function BoxList({ boxes, season, onPick, point }: ListProps) {
  const moved = boxes.filter((b) => b.moved.length);
  const groups = [...(moved.length ? [{ label: `Changed in ${season}`, boxes: moved, later: true }] : []), ...byPart(boxes).map((g) => ({ ...g, later: false }))];
  return (
    <div className="car-boxes">
      <p>Pick one in the picture, or here.</p>
      {groups.map(({ label, boxes, later }) => (
        <section key={label} className={later ? "later" : undefined}>
          <h2>{label}</h2>
          <ul>
            {boxes.map((b) => (
              <li key={b.code}>
                <button type="button" onClick={() => onPick(b.code)} {...point(b.code)}>
                  {b.name}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

/** Turn the camera to the picked box, or back to the whole car. */
function aim(engine: Engine, garage: Garage) {
  const narrow = window.innerWidth < 700;
  const [box, focus] = [garage.box(), garage.focus];
  if (!box || !focus) {
    // on a narrow picture, look more from the front: the car is shorter that way
    return engine.look({ yaw: narrow ? 0.95 : 0.62, pitch: narrow ? 0.3 : 0.24, focus: [narrow ? 0 : 0.2, 0.42, 0], room: narrow ? [5.6, 2.8] : [7, 2.7] });
  }
  const { low, high } = focus;
  const middle = low.map((n, k) => (n + high[k]) / 2);
  // of two boxes, look at the one on the near side
  const across = box.twin ? high[2] * 0.7 : 0;
  const size = Math.max(high[0] - low[0], box.twin ? high[2] * 0.6 : high[2] - low[2], (high[1] - low[1]) * 1.4);
  engine.look({
    yaw: Math.max(-0.95, Math.min(0.95, middle[0] * 0.42 + 0.32)),
    pitch: 0.62 - 0.36 * Math.min(1, middle[1] / 0.7), // the low ones from above
    focus: [middle[0], middle[1], across],
    room: [Math.max(2, size * 2), Math.max(1.2, size * 1.1)],
  });
}

function Articles({ label, articles }: { label: string; articles: [id: string, article: string][] }) {
  if (!articles.length) return null;
  return (
    <p>
      {label}:{" "}
      {articles.map(([id, article], i) => (
        <span key={id}>
          {i > 0 && ", "}
          <Link href={entryHref(id)}>Art. {article}</Link>
        </span>
      ))}
    </p>
  );
}
