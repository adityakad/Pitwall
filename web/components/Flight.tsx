"use client";

import { usePathname } from "next/navigation";
import { Component, useEffect, useRef } from "react";

type Air = typeof import("@/lib/flight/flight").air;

/** On every page: the canvas on which the lines of the rules fly from one page's picture to the
 * next one's (see lib/flight/flight.ts). It never takes a click, and shows nothing between flights. */
export function Flight() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const air = useRef<Air | null>(null);

  useEffect(() => {
    // an extra: loaded when the page has nothing better to do
    let gone = false;
    const prepare = async () => {
      const { air: loaded } = await import("@/lib/flight/flight");
      if (gone || !canvas.current) return;
      loaded.prepare(canvas.current);
      air.current = loaded;
    };
    const later = window.requestIdleCallback ?? ((run: () => void) => window.setTimeout(run, 800));
    const waiting = later(() => void prepare(), { timeout: 3000 });
    return () => {
      gone = true;
      (window.cancelIdleCallback ?? window.clearTimeout)(waiting);
    };
  }, []);

  return (
    <>
      <canvas ref={canvas} className="flight" aria-hidden="true" hidden />
      <Leaving path={usePathname()} onLeave={() => air.current?.leave()} />
    </>
  );
}

/** Says when the page is about to change, while everything on it is still in its place. Only a
 * class component is asked at that moment. */
class Leaving extends Component<{ path: string; onLeave: () => void }> {
  getSnapshotBeforeUpdate(before: { path: string }) {
    if (before.path !== this.props.path) this.props.onLeave();
    return null;
  }

  componentDidUpdate() {} // React wants one beside the other

  render() {
    return null;
  }
}
