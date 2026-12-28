"use client";

import { useRouter } from "next/navigation";
import { type PointerEvent, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { loadAtlas } from "@/lib/atlas";
import { air, moving } from "@/lib/flight/flight";
import { blocksOf, wallPicture } from "@/lib/flight/places";
import { type RawRule, type RuleNote, type State, loadRulebook, noteFor } from "@/lib/rulebook";
import { pointsOf } from "@/lib/scene/points";
import { SEASON } from "@/lib/season";

const LEGEND: { state: Exclude<State, "same">; name: string }[] = [
  { state: "amended", name: "reworded" },
  { state: "new", name: "new" },
  { state: "removed", name: "gone" },
];

/** The wall of rules itself is made on the server, as links to the chapters. This adds what needs a
 * mouse: the name of the rule pointed at, a click that opens it, and the legend as a filter. */
export function RuleWall({ next, counts, children }: { next: number; counts: Record<State, number>; children: ReactNode }) {
  const router = useRouter();
  const wall = useRef<HTMLDivElement>(null);
  const [only, setOnly] = useState<State | null>(null);
  const [tip, setTip] = useState<(RuleNote & { x: number; y: number }) | null>(null);
  const pointed = useRef<Element | null>(null);

  // The lines of the rules come from the page before, each to the block of its rule, and leave from
  // there. Before the first paint: the blocks wait for them.
  useLayoutEffect(() => {
    if (air.coming) wall.current!.dataset.landing = "yes";
  }, []);
  useEffect(() => {
    const el = wall.current!;
    let gone = false;
    let withdraw = () => {};
    const load = async () => {
      const [atlas, book] = await Promise.all([loadAtlas(), loadRulebook()]);
      if (gone) return;
      const show = () => void delete el.dataset.landing;
      if (!atlas || !book) return show();
      const blocks = blocksOf(atlas, book);
      const picture = () => wallPicture(el, pointsOf(atlas), blocks, book);
      withdraw = air.offer(el, picture);
      if (el.dataset.landing) air.land(el, picture(), show, 0.35);
    };
    // on a first visit, only what is ahead needs them
    const waiting = el.dataset.landing ? void load() : window.setTimeout(() => moving() && void load(), 2500);
    return () => {
      gone = true;
      window.clearTimeout(waiting ?? undefined);
      withdraw();
    };
  }, []);

  async function ruleAt(block: Element): Promise<RawRule | undefined> {
    const chapter = block.closest<HTMLElement>("[data-chapter]")?.dataset.chapter?.split(":");
    const book = await loadRulebook();
    if (!chapter || !book) return undefined;
    const rules = book.sections.find((s) => s.key === chapter[0])?.chapters.find((c) => c.id === chapter[1])?.rules;
    return rules?.[[...block.parentElement!.children].indexOf(block)];
  }

  async function point(event: PointerEvent) {
    const block = event.pointerType === "mouse" && event.target instanceof Element ? event.target.closest(".cells > i") : null;
    if (block === pointed.current) return;
    pointed.current = block;
    const rule = block && (await ruleAt(block));
    if (block !== pointed.current || !wall.current) return; // moved on while the names were loading
    if (!block || !rule) return setTip(null);
    const [at, frame] = [block.getBoundingClientRect(), wall.current.getBoundingClientRect()];
    setTip({ ...noteFor(rule, next), x: at.left + at.width / 2 - frame.left, y: at.top - frame.top });
  }

  return (
    <>
      <div className="wall-legend">
        <p>
          <i aria-hidden /> {counts.same.toLocaleString("en")} {SEASON < next ? "stay as they are" : "stayed as they were"} in {next}
        </p>
        {LEGEND.map(({ state, name }) => (
          <button key={state} type="button" aria-pressed={only === state} onClick={() => setOnly(only === state ? null : state)}>
            <i className={state} aria-hidden /> {counts[state].toLocaleString("en")} {name}
          </button>
        ))}
      </div>
      <div
        ref={wall}
        className="wall"
        data-scene
        data-only={only ?? undefined}
        onPointerMove={point}
        onPointerLeave={() => {
          pointed.current = null;
          setTip(null);
        }}
        onClickCapture={(event) => {
          // only a plain click on the rule whose name is showing; anything else follows the link
          if (!tip || event.button || event.metaKey || event.ctrlKey || event.shiftKey) return;
          if (!(event.target instanceof Element) || event.target !== pointed.current) return;
          event.preventDefault();
          event.stopPropagation();
          router.push(tip.href);
        }}
      >
        {children}
        {tip && (
          <p className="wall-tip" style={{ "--x": `${tip.x}px`, "--y": `${tip.y}px` } as React.CSSProperties} aria-hidden>
            <span className="article-id">{tip.number}</span> {tip.name}
            {tip.note && <strong>{tip.note}</strong>}
          </p>
        )}
      </div>
    </>
  );
}
