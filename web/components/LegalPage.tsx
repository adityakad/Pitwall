import type { ReactNode } from "react";
import type { SharedRuling } from "@/lib/legal/types";
import { REPOSITORY } from "@/lib/site";
import { PageHeader } from "./PageHeader";
import { WasThatLegal } from "./WasThatLegal";

export function LegalPage({ opened, children }: { opened?: SharedRuling; children?: ReactNode }) {
  return (
    <div className="page legal-page">
      <PageHeader />
      <main id="content">{children ?? <WasThatLegal opened={opened} />}</main>
      <footer className="page-footer">
        <a href={REPOSITORY}>Code on GitHub</a> · Not affiliated with the FIA. Check the official documents before relying on a verdict.
      </footer>
    </div>
  );
}
