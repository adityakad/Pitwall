"use client";

import { useEffect } from "react";

/** Opens the chapter that holds what the address points at: a link to it from another page doesn't. */
export function OpenAtHash() {
  useEffect(() => {
    const open = () => {
      const target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
      const chapter = target?.closest("details");
      if (!target || !chapter) return;
      chapter.open = true;
      target.scrollIntoView();
    };
    open();
    addEventListener("hashchange", open);
    return () => removeEventListener("hashchange", open);
  }, []);
  return null;
}
