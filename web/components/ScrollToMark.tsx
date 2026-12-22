"use client";

import { useEffect } from "react";

export function ScrollToMark() {
  useEffect(() => {
    document.getElementById("quote")?.scrollIntoView({ block: "center" });
  }, []);
  return null;
}
