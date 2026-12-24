"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { air, arrive } from "@/lib/flight/flight";
import { entryHref } from "@/lib/regulations";
import { type Sequence, type Verdict, judge, litAt, remark, seconds, sequence } from "@/lib/start/lights";
import { GridRenderer } from "@/lib/start/renderer";
import { FALSE_START, FORMATION, LIGHTS, STEPS, type StartStep, articleOf, clock, clockAt, placeFrom } from "@/lib/start/steps";
import { type CarState, YOU, carAt, CARS, lampsAt, launch, poseAt, startAt } from "@/lib/start/story";

const WHEEL = 0.357; // m, radius
const BEST_KEY = "pitwall:best-start";
const LAMP = 190; // ms from one light to the next, when the grid has just come together
const AGAIN = 1200; // ms of blue when it isn't the first time

type Stage = "ready" | "running" | "false" | "done";
/** One start: read and written by the drawing loop, not by React. */
interface Run {
  sequence: Sequence;
  out: number; // when the lights were seen to go out; Infinity until then
  went: number; // when you moved off
}

/** The last forty minutes before a race: scrolling runs the clock, and the last step is yours. */
export function StartScene() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const clockRef = useRef<HTMLDivElement>(null);
  const stepsRef = useRef<HTMLOListElement>(null);
  const lampsRef = useRef<HTMLSpanElement>(null);
  const againRef = useRef<HTMLButtonElement>(null);
  const run = useRef<Run | null>(null);
  const wake = useRef(() => {});
  const [failed, setFailed] = useState(false);
  const [stage, setStage] = useState<Stage>("ready");
  const [ms, setMs] = useState(0);
  const [best, setBest] = useState<number | null>(null);
  const [early, setEarly] = useState(false); // moved before the third light: no harm done
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setBest(Number(localStorage.getItem(BEST_KEY)) || null);
  }, []);

  useEffect(() => {
    // not at once: in development, React starts everything twice, and a canvas gives out its
    // drawing context only once
    let stop = () => {};
    const begun = setTimeout(() => (stop = play()));
    return () => {
      clearTimeout(begun);
      stop();
    };
  }, []);

  /** Set up the scene and keep it in step with the page. Returns what stops it. */
  function play() {
    // kept here: on the way to another page, the last events come when React has let go of them
    const canvas = canvasRef.current!;
    const timer = clockRef.current!;
    const steps = stepsRef.current!;
    const lampsEl = lampsRef.current!;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const renderer = GridRenderer.create(canvas, window.innerWidth < 700 ? 2600 : 5200);
    if (!renderer) setFailed(true);
    renderer?.setLook(canvas);

    let raf = 0;
    let awake = 0; // seconds left to draw: nothing is drawn while nothing moves
    let last = performance.now();
    let place = 0;
    let goal = 0;
    let slow = 0;
    let ratio = Math.min(window.devicePixelRatio || 1, 2);
    let middles: number[] = [];
    let opened = false;
    let held = false; // drawn, but the points are still on their way from the page before
    let landed = -Infinity; // when they came
    let withdraw = () => {};
    let began = false; // scrolled past the title, over which all five lights are on

    const measure = () => {
      middles = [...steps.children].map((li) => {
        const box = li.getBoundingClientRect();
        return box.top + window.scrollY + box.height / 2;
      });
      scrolled();
    };
    const scrolled = () => {
      goal = placeFrom(middles, window.scrollY + window.innerHeight / 2);
      if (still) goal = Math.round(goal);
      began = window.scrollY > window.innerHeight * 0.45;
      timer.classList.toggle("shown", began);
      if (run.current && steps.lastElementChild!.getBoundingClientRect().top > window.innerHeight) {
        run.current = null; // walked away from the grid
        setStage("ready");
      }
      wake.current();
    };
    wake.current = () => {
      if (held) return;
      if (awake <= 0) {
        last = performance.now();
        raf = requestAnimationFrame(frame);
      }
      awake = 1.5;
    };

    function frame(now: number) {
      const dt = Math.min(0.05, (now - last) / 1000);
      slow = now - last > 34 ? slow + 1 : Math.max(0, slow - 0.25);
      if (slow > 30 && ratio > 1) {
        ratio = Math.max(1, ratio * 0.7); // fewer pixels, not fewer frames
        slow = 0;
      }
      last = now;
      place = still ? goal : place + (goal - place) * (1 - Math.exp(-dt * 7));
      if (Math.abs(goal - place) < 0.0005) place = goal;
      else awake = Math.max(awake, 0.5);

      const label = clockAt(place);
      const digits = timer.firstElementChild!;
      if (digits.textContent !== label) digits.textContent = label;
      timer.classList.toggle("words", !/^\d/.test(label));

      const state = run.current;
      const pose = poseAt(place);
      const landing = !opened && !!renderer && air.coming;
      let lamps = began ? lampsAt(place) : { red: 5, green: 0, blue: 0 };
      if (landing || (!began && now - landed < LAMP * 5)) {
        lamps.red = landing ? 0 : Math.floor((now - landed) / LAMP); // the lights come on last, one by one
        awake = Math.max(awake, 0.5);
      }
      let cars: CarState[] = [];
      let lit = "";
      if (state) {
        const { sequence: seq } = state;
        const gone = state.went < Infinity && state.out === Infinity; // a false start: the lights stay as they are
        const at = gone ? state.went : now;
        if (at >= seq.out && state.out === Infinity) state.out = now;
        const red = litAt({ ...seq, out: state.out }, at);
        const flash = still || Math.floor((seq.first - now) / 340) % 2 === 0;
        lamps = { red, green: 0, blue: now < seq.first && flash ? 1 : 0 };
        lit = now < seq.first ? "pre" : state.out < Infinity ? "out" : String(red);
        const yours = (now - state.went) / 1000;
        cars = startAt((now - state.out) / 1000, state.out === Infinity ? -1 : yours);
        if (gone) cars[YOU].x += 1.4 * (1 - Math.exp(-Math.max(0, yours) * 5)); // the lurch that gives it away
        if (!still && state.out < Infinity) {
          // the camera goes with you, then lets you go
          const follow = Math.min(yours, 2.6) + 0.9 * (1 - Math.exp(-Math.max(0, yours - 2.6) / 0.9));
          pose.target = [pose.target[0] + launch(follow).distance * 0.97, pose.target[1], pose.target[2]];
        }
        if (!gone && (state.out === Infinity || (now - Math.max(state.out, state.went === Infinity ? now : state.went)) / 1000 < 9)) awake = Math.max(awake, 0.5);
      } else {
        cars = Array.from({ length: CARS }, (_, i) => carAt(i, place));
        // two looks at the panels: they flash, but not for longer than the rules say
        if (lamps.blue && !still) lamps = { ...lamps, blue: Math.floor(now / 340) % 2 };
        if (lampsAt(place).blue && goal === place && (blueSince ||= now) && now - blueSince < 5000) awake = Math.max(awake, 0.5);
        if (!lampsAt(place).blue) blueSince = 0;
      }
      if (lampsEl.dataset.lit !== lit) lampsEl.dataset.lit = lit;

      const { clientWidth: width, clientHeight: height } = canvas;
      if (renderer && width) {
        const wide = width >= 900;
        const narrow = Math.min(2.1, Math.max(1, (1.05 * height) / width));
        // on a phone, the title stands below the gantry instead of beside it
        if (!wide && place < 1) pose.target = [pose.target[0] + 22 * (1 - place), pose.target[1], pose.target[2]];
        renderer.draw(
          {
            pose: { ...pose, distance: pose.distance * narrow },
            shift: wide ? [0.24, 0.02] : [0, 0.22],
            place,
            cars: cars.map((c) => ({ ...c, spin: (c.x / WHEEL) % (Math.PI * 2) })),
            lamps,
          },
          width,
          height,
          ratio,
        );
        if (!opened) withdraw = air.offer(canvas, () => renderer.picture());
        opened = true;
        if (landing) {
          held = true;
          awake = 0;
          return arrive(canvas, renderer.picture(), () => {
            held = false;
            landed = performance.now();
            wake.current();
          });
        }
      }
      awake -= dt;
      if (awake > 0) raf = requestAnimationFrame(frame);
    }
    let blueSince = 0;

    const relook = () => {
      renderer?.setLook(canvas);
      wake.current();
    };
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    scheme.addEventListener("change", relook);
    window.addEventListener("scroll", scrolled, { passive: true });
    const sizes = new ResizeObserver(measure);
    sizes.observe(steps);
    sizes.observe(canvas);
    measure();
    place = goal;
    return () => {
      cancelAnimationFrame(raf);
      wake.current = () => {};
      scheme.removeEventListener("change", relook);
      window.removeEventListener("scroll", scrolled);
      sizes.disconnect();
      withdraw();
      renderer?.dispose();
    };
  }

  function begin() {
    const first = stage === "ready";
    run.current = { sequence: sequence(performance.now(), Math.random(), first ? undefined : AGAIN), out: Infinity, went: Infinity };
    setStage("running");
    setEarly(false);
    setCopied(false);
    wake.current();
  }

  function go(at: number) {
    const state = run.current;
    if (!state || state.went < Infinity) return;
    const verdict: Verdict = judge({ ...state.sequence, out: state.out }, at);
    if (verdict.kind === "wait") return setEarly(true);
    state.went = at;
    wake.current();
    if (verdict.kind === "false") return setStage("false");
    setMs(verdict.ms);
    setStage("done");
    if (best === null || verdict.ms < best) {
      setBest(verdict.ms);
      localStorage.setItem(BEST_KEY, String(verdict.ms));
    }
  }

  // while the lights are on, the whole screen is the clutch
  useEffect(() => {
    if (stage !== "running") return;
    const press = (e: PointerEvent) => e.isPrimary && e.button === 0 && go(e.timeStamp);
    const key = (e: KeyboardEvent) => {
      if (e.key !== " " && e.key !== "Enter") return;
      e.preventDefault();
      if (!e.repeat) go(e.timeStamp);
    };
    window.addEventListener("pointerdown", press);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", press);
      window.removeEventListener("keydown", key);
    };
  });

  // the button was gone while the lights were on: give the keyboard its place back, but not so
  // soon that a second press on the space bar starts the next round
  useEffect(() => {
    if (stage !== "done" && stage !== "false") return;
    const back = setTimeout(() => {
      if (document.activeElement === document.body) againRef.current?.focus({ preventScroll: true });
    }, 700);
    return () => clearTimeout(back);
  }, [stage]);

  async function share() {
    const url = `${location.origin}/start#lights`;
    const text = `I reacted in ${seconds(ms)} s when the lights went out. Your turn:`;
    try {
      if (navigator.share && window.matchMedia("(pointer: coarse)").matches) await navigator.share({ text, url });
      else {
        await navigator.clipboard.writeText(`${text} ${url}`);
        setCopied(true);
      }
    } catch {
      // closed the share sheet, or the browser keeps the clipboard to itself
    }
  }

  return (
    <div className={failed ? "start no-scene" : "start"}>
      <canvas ref={canvasRef} className="start-canvas" aria-hidden="true" data-scene />
      <div ref={clockRef} className="start-clock" aria-hidden="true">
        <span>{clock(STEPS[0].at!)}</span>
        <small>to the formation lap</small>
      </div>
      <section className="start-hero">
        <h1>Forty minutes to lights out</h1>
        <p>
          What happens on the grid before a race is written down almost to the second. Scroll to run the clock. At
          the end, the start is yours.
        </p>
        <a href="#lights">Skip to the lights</a>
      </section>
      <ol ref={stepsRef} className="start-steps">
        {STEPS.map((step, i) => (
          <li key={step.title} id={i === LIGHTS ? "lights" : undefined} className={i === LIGHTS ? `start-game ${stage}` : undefined}>
            <article className="start-card">
              {i < LIGHTS || stage === "ready" ? (
                <Step step={step} />
              ) : (
                <div role="status">
                  {stage === "running" && (
                    <p className="start-hint">
                      {early ? "Easy. Until the third red light, moving isn't a false start. From then on it is." : "Go when the lights go out: tap, click or press space."}
                    </p>
                  )}
                  {stage === "false" && <FalseStart />}
                  {stage === "done" && (
                    <>
                      <p className="start-time">
                        <strong>{seconds(ms)}</strong> s
                      </p>
                      <p>{remark(ms)}</p>
                      <p className="start-best">{best === ms ? "Your best so far." : `Your best: ${seconds(best!)} s.`} Your screen and mouse are part of every time.</p>
                    </>
                  )}
                </div>
              )}
              {i === LIGHTS && (
                <>
                  <span ref={lampsRef} className="start-lamps" aria-hidden="true">
                    {[1, 2, 3, 4, 5].map((n) => (
                      <span key={n} />
                    ))}
                  </span>
                  {stage !== "running" && (
                    <p className="start-actions">
                      <button ref={againRef} type="button" onClick={begin}>
                        {stage === "ready" ? "Take the start" : "Again"}
                      </button>
                      {stage === "done" && (
                        <button type="button" className="quiet" onClick={share}>
                          {copied ? "Copied" : "Challenge a friend"}
                        </button>
                      )}
                    </p>
                  )}
                </>
              )}
            </article>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Step({ step }: { step: StartStep }) {
  const i = STEPS.indexOf(step);
  return (
    <>
      <p className="start-when">{step.at === null ? step.label : i === FORMATION ? "0:00" : `${clock(step.at)} to go`}</p>
      <h2>{step.title}</h2>
      <p>{step.text}</p>
      <Quote step={step} />
    </>
  );
}

function Quote({ step }: { step: Pick<StartStep, "entry" | "quote"> }) {
  return (
    <>
      <blockquote className="quote">
        <span>{step.quote}</span>
      </blockquote>
      <p className="start-source">
        <Link href={entryHref(step.entry, step.quote)}>Art. {articleOf(step)}</Link>
        {step.quote.includes("TTCS") && <span>TTCS is the rulebook&apos;s word for a Sprint or a Race.</span>}
      </p>
    </>
  );
}

function FalseStart() {
  return (
    <>
      <p className="start-false">False start</p>
      <p>
        From the third red light on, a car must stand still. The stewards choose the penalty: five seconds, ten
        seconds, a drive-through or a stop-and-go.
      </p>
      <Quote step={FALSE_START} />
    </>
  );
}
