import type { Metadata } from "next";
import { LegalPage } from "@/components/LegalPage";
import { PATH } from "@/lib/legal/ruling";

export const metadata: Metadata = {
  title: "Was that legal? · PitWall",
  description: "Describe something that happened in Formula 1: the rule for it, word for word, and the penalty it carries.",
  alternates: { canonical: PATH },
};

export default function WasThatLegalPage() {
  return <LegalPage />;
}
