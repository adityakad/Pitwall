import Link from "next/link";

export default function NotFound() {
  return (
    <div className="page">
      <header className="topbar">
        <Link href="/" className="brand">
          Pit<span>Wall</span>
        </Link>
      </header>
      <main className="page-main empty-page">
        <h1>Page not found</h1>
        <p>
          <Link href="/">Ask a question</Link> or <Link href="/regulations">browse the regulations</Link>.
        </p>
      </main>
    </div>
  );
}
