"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { changesHref } from "@/lib/changes";
import type { Engine } from "@/lib/scene/engine";
import type { PartKey } from "@/lib/scene/parts";
import { type Press, dragAndPick, startSmallScene } from "@/lib/scene/small";
import { SEASON } from "@/lib/season";

interface Props {
  ids: string[];
  season: number;
  seasons: number[];
  part?: PartKey;
  boxes?: string; // where to see the boxes that change, if any do
}

/** The car made of rules, with the ones that change lit up. Picking a part lists its changes; the
 * links under the car do the same. */
export function ChangesCar({ ids, season, seasons, part, boxes }: Props) {
  const router = useRouter();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const engineRef = useRef<Engine | null>(null);
  const press = useRef<Press | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const start = useRef(part);

  useEffect(() => {
    const stop = startSmallScene(canvasRef.current!, {
      setup: (engine) => engine.setPart(start.current ?? null, true),
      onReady(engine) {
        engineRef.current = engine;
        setReady(true);
      },
      onFail: () => setFailed(true),
    });
    return () => {
      stop();
      engineRef.current = null;
    };
  }, []);

  const lit = ids.join("\n"); // the same rules, the same light: a filter doesn't play it again
  useEffect(() => {
    if (ready) engineRef.current?.setLater(lit.split("\n"));
  }, [ready, lit]);
  useEffect(() => {
    if (ready) engineRef.current?.setPart(part ?? null, true);
  }, [ready, part]);

  if (failed) return null; // no WebGL: the links below still work
  return (
    <figure className="changes-car" data-scene>
      <canvas
        ref={canvasRef}
        aria-hidden="true"
        {...dragAndPick(press, engineRef, (hit) => {
          const picked = hit && "part" in hit ? hit.part : undefined;
          router.push(changesHref({ season, part: picked === part ? undefined : picked }, seasons), { scroll: false });
        })}
      />
      <figcaption>
        Every point is a line of the rules. <span className="lit">Amber</span> is a rule that {season > SEASON ? "changes" : "changed"} in {season}.
        {boxes && (
          <>
            {" "}
            <Link href={boxes}>See which of its sizes {season > SEASON ? "change" : "changed"}</Link>
          </>
        )}
      </figcaption>
    </figure>
  );
}
