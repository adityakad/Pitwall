"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type PointerEvent, useEffect, useMemo, useRef, useState } from "react";
import { type Layout, type Track, heat, idNow, layoutOf, rulesNow, unpack } from "@/lib/replay";
import { type RuleNote, loadRulebook, noteFor } from "@/lib/rulebook";

export interface ReplayDay {
  date: string; // "1 October 2026"
  short: string; // "1 Oct"
  year: string;
  rules: number;
  issues: { slug: string; name: string; rules: number | null }[];
}

interface Props {
  days: ReplayDay[];
  sections: { letter: string; name: string; tracks: string }[];
  season: number; // whose rules are shown
}

const STEP = 620; // ms a day stays on

type Colour = [number, number, number];
const mix = (a: Colour, b: Colour, t: number) => `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * t)).join(" ")})`;

/** The rulebook as blocks, one for each rule, and the days it was changed on. The blocks that
 * change on a day light up, and cool down with each day that follows. */
export function Replay({ days, sections, season }: Props) {
  const router = useRouter();
  const last = days.length - 1;
  const [day, setDay] = useState(last);
  const [playing, setPlaying] = useState(false);
  const [tip, setTip] = useState<(RuleNote & { x: number; y: number; on: number }) | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const picture = useRef<{ show(day: number): void; layout(): Layout } | null>(null);
  const tracks = useMemo(() => sections.map((s) => unpack(s.tracks)), [sections]);
  const all = useMemo(() => tracks.flat(), [tracks]);
  const pointed = useRef(-1);
  const letters = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const made = draw(canvas.current!, all, tracks.map((t) => t.length), last, ({ slabs }) =>
      slabs.forEach(({ x }, i) => ((letters.current!.children[i] as HTMLElement).style.left = `${x}px`)),
    );
    picture.current = made;
    return made.stop;
  }, [all, tracks, last]);
  useEffect(() => picture.current?.show(day), [day]);

  // It plays once by itself, when it comes into view.
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const seen = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      seen.disconnect();
      setDay(0);
      setPlaying(true);
    }, { threshold: 0.35 });
    seen.observe(canvas.current!);
    return () => seen.disconnect();
  }, []);
  useEffect(() => {
    if (!playing) return;
    const timer = window.setTimeout(() => (day < last ? setDay(day + 1) : setPlaying(false)), STEP);
    return () => window.clearTimeout(timer);
  }, [playing, day, last]);

  async function point(event: PointerEvent) {
    const frame = canvas.current!.getBoundingClientRect();
    const { cells, size } = picture.current!.layout();
    const [x, y] = [event.clientX - frame.left, event.clientY - frame.top];
    const at = cells.findIndex((c) => x >= c.x && x < c.x + size && y >= c.y && y < c.y + size);
    if (at === pointed.current) return;
    pointed.current = at;
    const book = at < 0 ? null : await loadRulebook();
    if (pointed.current !== at) return; // moved on while the names were loading
    const rule = book?.sections.flatMap(rulesNow)[at];
    if (!rule) return setTip(null);
    setTip({ ...noteFor([idNow(rule), rule[1]], season), x: cells[at].x + size / 2, y: cells[at].y, on: all[at].on.length });
  }

  const now = days[day];
  const most = Math.max(...days.map((d) => d.rules));
  return (
    <section className="replay" aria-labelledby="replay-heading" data-scene>
      <header>
        <h2 id="replay-heading">How the {season} rulebook got its words</h2>
        <p>
          One block for each of its {all.length.toLocaleString("en")} rules. A block <em className="hot">lights up</em> on the day the FIA
          writes or rewords its rule, and then cools down.
        </p>
      </header>

      <div className="replay-picture">
        <ul ref={letters} aria-hidden="true">
          {sections.map(({ letter, name }) => (
            <li key={letter}>
              {letter}
              <span>{name}</span>
            </li>
          ))}
        </ul>
        <canvas
          ref={canvas}
          aria-hidden="true"
          onPointerMove={point}
          onPointerLeave={() => {
            pointed.current = -1;
            setTip(null);
          }}
          onClick={() => tip && router.push(tip.href)}
        />
        {tip && (
          <p className="wall-tip" style={{ "--x": `${tip.x}px`, "--y": `${tip.y}px` } as React.CSSProperties} aria-hidden="true">
            <span className="article-id">{tip.number}</span> {tip.name}
            <strong>{tip.on ? `Changed on ${tip.on} ${tip.on === 1 ? "day" : "days"}` : "Never changed"}</strong>
          </p>
        )}
      </div>

      <div className="replay-controls">
        <button
          type="button"
          onClick={() => {
            if (!playing && day === last) setDay(0);
            setPlaying(!playing);
          }}
        >
          <svg viewBox="0 0 20 20" aria-hidden="true">
            {playing ? <path d="M5 4h3.5v12H5zM11.5 4H15v12h-3.5z" /> : <path d="M5.5 3.5v13l11-6.5z" />}
          </svg>
          {playing ? "Pause" : "Replay"}
        </button>
        <div className="replay-days" style={{ "--n": days.length, "--at": day } as React.CSSProperties}>
          <ol aria-hidden="true">
            {days.map(({ date, short, year, rules }, i) => (
              <li key={date} className={i === day ? "now" : undefined} style={{ "--h": rules / most } as React.CSSProperties}>
                <span>{rules || ""}</span>
                <i />
                <small>
                  <span>{short}</span>
                  {year !== days[i - 1]?.year && <b>{year}</b>}
                </small>
              </li>
            ))}
          </ol>
          <input
            type="range"
            min={0}
            max={last}
            value={day}
            aria-label="Day"
            aria-valuetext={`${now.date}: ${now.rules} rules changed`}
            onChange={(event) => {
              setPlaying(false);
              setDay(Number(event.target.value));
            }}
          />
        </div>
      </div>

      {/* all days in one place, one of them in sight: the page below stays where it is */}
      <div className="replay-now">
        {days.map(({ date, rules, issues }, i) => (
          <div key={date} className={i === day ? "on" : undefined}>
            <p>
              <strong>{date}</strong>
              <span>{rules ? `${rules.toLocaleString("en")} ${rules === 1 ? "rule" : "rules"} changed` : "The first issues"}</span>
            </p>
            <ul>
              {issues.map(({ slug, name, rules: own }) => (
                <li key={slug}>
                  <Link href={`/regulations/log/${slug}`} prefetch={false}>
                    {name}
                  </Link>
                  <span> {own === null ? "" : own || "no changes"}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

/** Draws the blocks, and keeps drawing only while one of them is still on its way to its colour. */
function draw(canvas: HTMLCanvasElement, tracks: Track[], counts: number[], first: number, placed: (layout: Layout) => void) {
  const pen = canvas.getContext("2d");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const dark = matchMedia("(prefers-color-scheme: dark)");
  const warmth = new Float32Array(tracks.length);
  const presence = new Float32Array(tracks.length);
  let layout = layoutOf(counts, canvas.clientWidth || 300);
  let day = first;
  let frame = 0;
  let colours: { block: Colour; hot: Colour; white: Colour };

  function readColours() {
    const probe = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
    const of = (value: string): Colour => {
      probe.fillStyle = value.trim();
      probe.fillRect(0, 0, 1, 1);
      return [...probe.getImageData(0, 0, 1, 1).data.slice(0, 3)] as Colour;
    };
    const style = getComputedStyle(canvas);
    const [ink, ground] = [of(style.getPropertyValue("--text")), of(style.getPropertyValue("--bg"))];
    const block = ground.map((v, i) => v + (ink[i] - v) * 0.2) as Colour;
    colours = { block, hot: of(style.getPropertyValue("--scene-hot")), white: dark.matches ? [255, 214, 190] : [120, 0, 0] };
  }

  function resize() {
    const width = canvas.clientWidth;
    if (!width) return;
    layout = layoutOf(counts, width);
    placed(layout);
    const scale = Math.min(3, devicePixelRatio || 1);
    canvas.width = Math.round(width * scale);
    canvas.height = Math.ceil(layout.height * scale);
    canvas.style.height = `${layout.height}px`;
    pen?.setTransform(scale, 0, 0, scale, 0, 0);
    paint();
  }

  function paint() {
    if (!pen) return;
    const { size, cells, height } = layout;
    pen.clearRect(0, 0, canvas.clientWidth, height + 1);
    const full = size - Math.max(1, size * 0.16);
    cells.forEach(({ x, y }, i) => {
      const warm = warmth[i];
      const there = presence[i];
      // not written yet: a dot where it will stand. Just changed: a little larger than the rest.
      const side = full * (0.26 + 0.74 * there) * (1 + 0.28 * Math.max(0, warm - 0.62));
      const at = (full - side) / 2;
      pen.fillStyle = warm > 0.9 ? mix(colours.hot, colours.white, (warm - 0.9) * 4) : mix(colours.block, colours.hot, Math.min(1, warm * 1.12));
      pen.fillRect(x + at, y + at, side, side);
    });
  }

  function step() {
    frame = 0;
    const jump = still.matches ? 1 : 0.16;
    let moving = false;
    tracks.forEach((track, i) => {
      const [warm, there] = [heat(track, day), track.from <= day ? 1 : 0];
      // on at once, off slowly
      warmth[i] += (warm - warmth[i]) * (warm > warmth[i] ? Math.min(1, jump * 2.5) : jump);
      presence[i] += (there - presence[i]) * jump;
      if (Math.abs(warm - warmth[i]) + Math.abs(there - presence[i]) > 0.004) moving = true;
      else [warmth[i], presence[i]] = [warm, there];
    });
    paint();
    if (moving) frame = requestAnimationFrame(step);
  }

  const again = () => {
    readColours();
    paint();
  };
  readColours();
  tracks.forEach((track, i) => ([warmth[i], presence[i]] = [heat(track, day), track.from <= day ? 1 : 0]));
  const size = new ResizeObserver(resize);
  size.observe(canvas.parentElement!);
  dark.addEventListener("change", again);
  resize();
  return {
    layout: () => layout,
    show(next: number) {
      day = next;
      if (!frame) frame = requestAnimationFrame(step);
    },
    stop() {
      cancelAnimationFrame(frame);
      size.disconnect();
      dark.removeEventListener("change", again);
    },
  };
}
