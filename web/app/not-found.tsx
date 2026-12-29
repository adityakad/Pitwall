import Link from "next/link";
import { PageHeader } from "@/components/PageHeader";

export default function NotFound() {
  return (
    <div className="page">
      <PageHeader />
      <main id="content" className="page-main empty-page">
        <h1>Page not found</h1>
        <p>
          <Link href="/">Ask a question</Link> or <Link href="/regulations">browse the regulations</Link>.
        </p>
      </main>
    </div>
  );
}
