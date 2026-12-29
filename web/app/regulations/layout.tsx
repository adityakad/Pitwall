import { PageHeader } from "@/components/PageHeader";

export default function RegulationsLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="page">
      <PageHeader />
      <main id="content" className="page-main">{children}</main>
      <footer className="page-footer">
        Text of the 2026 and 2027 FIA Formula 1 Regulations as published by the FIA. Not affiliated
        with the FIA: the official PDFs are authoritative.
      </footer>
    </div>
  );
}
