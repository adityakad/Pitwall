import Link from "next/link";
import { SiteNav } from "@/components/SiteNav";

export default function RegulationsLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="page">
      <header className="topbar">
        <Link href="/" className="brand">
          Pit<span>Wall</span>
        </Link>
        <SiteNav current="regulations" />
      </header>
      <main className="page-main">{children}</main>
      <footer className="page-footer">
        Text of the 2026 FIA Formula 1 Regulations as published by the FIA. Not affiliated with the
        FIA: the official PDFs are authoritative.
      </footer>
    </div>
  );
}
