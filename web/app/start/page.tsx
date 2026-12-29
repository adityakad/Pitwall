import type { Metadata } from "next";
import { PageHeader } from "@/components/PageHeader";
import { StartScene } from "@/components/StartScene";
import { SEASON } from "@/lib/season";
import { REPOSITORY } from "@/lib/site";

export const metadata: Metadata = {
  title: "Forty minutes to lights out · PitWall",
  description: "The last forty minutes before a Formula 1 race, by the rules. Then five red lights, and your reaction time.",
};

export default function StartPage() {
  return (
    <div className="page start-page">
      <PageHeader />
      <main id="content">
        <StartScene />
      </main>
      <footer className="page-footer">
        From the {SEASON} Sporting Regulations; every quote is checked against the FIA&apos;s PDF. <a href={REPOSITORY}>Code on GitHub</a> · Not affiliated with
        the FIA.
      </footer>
    </div>
  );
}
