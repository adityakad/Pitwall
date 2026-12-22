import Link from "next/link";

export function SiteNav({ current }: { current: "ask" | "regulations" }) {
  return (
    <nav className="site-nav" aria-label="Main">
      <Link href="/" aria-current={current === "ask" ? "page" : undefined}>
        Ask
      </Link>
      <Link href="/regulations" aria-current={current === "regulations" ? "page" : undefined}>
        Regulations
      </Link>
    </nav>
  );
}
