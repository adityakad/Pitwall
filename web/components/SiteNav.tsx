import Link from "next/link";

export function SiteNav({ current }: { current: "ask" | "regulations" | "changes" | "car" | "legal" | "daily" | "start" | "evals" | null }) {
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
      <Link href="/was-that-legal" className="wide-only" aria-current={current === "legal" ? "page" : undefined}>
        Was that legal?
      </Link>
      <Link href="/car" className="wide-only" aria-current={current === "car" ? "page" : undefined}>
        Car
      </Link>
      <Link href="/daily" className="wide-only" aria-current={current === "daily" ? "page" : undefined}>
        Daily
      </Link>
      <Link href="/start" className="wide-only" aria-current={current === "start" ? "page" : undefined}>
        Race start
      </Link>
      <Link href="/evals" aria-current={current === "evals" ? "page" : undefined}>
        Evals
      </Link>
    </nav>
  );
}
