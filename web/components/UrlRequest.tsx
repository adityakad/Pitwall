"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

type Asked = { ask: string | null; part: string | null };

/** Reports ?ask= and ?part= each time a link brings them, also while the page is already open. */
export function UrlRequest(props: { onRequest: (asked: Asked) => void }) {
  return (
    <Suspense>
      <Watch {...props} />
    </Suspense>
  );
}

function Watch({ onRequest }: { onRequest: (asked: Asked) => void }) {
  const params = useSearchParams();
  const [ask, part] = [params.get("ask"), params.get("part")];
  useEffect(() => {
    if (ask || part) onRequest({ ask, part });
  }, [ask, part, onRequest]);
  return null;
}
