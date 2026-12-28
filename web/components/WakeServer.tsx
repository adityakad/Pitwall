"use client";

import { useEffect } from "react";
import { checkHealth } from "@/lib/api";

/** On every page. The free API host sleeps when nobody asks, and takes about 40 seconds to start:
 * it may as well do that while the visitor is still reading. The home page asks by itself, as it
 * also says how far the server is. */
export function WakeServer() {
  useEffect(() => {
    if (window.location.pathname !== "/") void checkHealth();
  }, []);
  return null;
}
