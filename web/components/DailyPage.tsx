import { FIRST, articleOf, questionOf } from "@/lib/daily/questions";
import { today } from "@/lib/daily/days";
import { REPOSITORY } from "@/lib/site";
import { DailyQuestion } from "./DailyQuestion";
import { PageHeader } from "./PageHeader";

export function DailyPage({ day }: { day: string }) {
  const question = questionOf(day);
  return (
    <div className="page daily-page">
      <PageHeader />
      <main id="content">
        <DailyQuestion key={day} day={day} today={today()} first={FIRST} question={question} article={articleOf(question)} />
      </main>
      <footer className="page-footer">
        <p>
          The questions and their answers are prepared in advance, and a test checks every quote against the FIA&apos;s documents. A question that names no year has the same
          answer in 2026 and 2027. What you answered stays in this browser.
        </p>
        <a href={REPOSITORY}>Code on GitHub</a> · Not affiliated with the FIA.
      </footer>
    </div>
  );
}
