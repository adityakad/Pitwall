import Link from "next/link";

export function SiteNav({ current }: { current: "ask" | "regulations" | "changes" | "evals" | null }) {
  return (
    <nav className="site-nav" aria-label="Main">
      <Link href="/" aria-current={current === "ask" ? "page" : undefined}>
        Ask
      </Link>
      <Link href="/regulations" aria-current={current === "regulations" ? "page" : undefined}>
        <span className="wide">Regulations</span>
        <span className="narrow">Rules</span>
      </Link>
      <Link href="/regulations/changes" aria-current={current === "changes" ? "page" : undefined}>
        Changes
      </Link>
      <Link href="/evals" aria-current={current === "evals" ? "page" : undefined}>
        Evals
      </Link>
    </nav>
  );
}
