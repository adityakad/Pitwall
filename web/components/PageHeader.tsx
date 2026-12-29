"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { CommandPalette } from "./CommandPalette";
import { SiteNav } from "./SiteNav";

/** The bar at the top of every page but the chat, which has its own. */
export function PageHeader() {
  const path = usePathname();
  const current =
    path === "/evals" ? "evals"
    : path === "/start" ? "start"
    : path === "/car" ? "car"
    : path.startsWith("/was-that-legal") ? "legal"
    : path.startsWith("/daily") ? "daily"
    : path === "/regulations/changes" ? "changes"
    : path.startsWith("/regulations") ? "regulations"
    : null;
  return (
    <header className="topbar">
      <Link href="/" className="brand">
        Pit<span>Wall</span>
      </Link>
      <CommandPalette />
      <SiteNav current={current} />
    </header>
  );
}
