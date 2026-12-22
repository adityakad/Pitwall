import type { Metadata } from "next";
import Link from "next/link";
import { cache } from "react";
import { AnswerView } from "@/components/AnswerView";
import { PageHeader } from "@/components/PageHeader";
import { asResponse, getShared } from "@/lib/shared";

export const dynamic = "force-dynamic";

type Props = { params: Promise<{ token: string }> };

const open = cache(getShared);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const shared = await open((await params).token);
  return {
    title: shared ? `${shared.question} · PitWall` : "Not a PitWall answer",
    description: shared?.answer.slice(0, 200),
    openGraph: shared ? { title: shared.question, description: shared.answer.slice(0, 200), type: "article" } : undefined,
  };
}

export default async function SharedAnswerPage({ params }: Props) {
  const shared = await open((await params).token);
  const day = shared && new Date(`${shared.answered_on}T00:00:00Z`);
  return (
    <div className="page">
      <PageHeader />
      <main className="page-main shared">
        {shared && day ? (
          <>
            <h1>{shared.question}</h1>
            <p className="shared-from">
              Answered by PitWall on{" "}
              <time dateTime={shared.answered_on}>
                {day.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })}
              </time>
              .
              {shared.outdated && " The regulations have been updated since: some quotes below are no longer in them."}
            </p>
            <AnswerView response={asResponse(shared)} messageId="shared" outdated={shared.outdated} />
            <p className="ask-about">
              <Link href="/" className="cta">
                Ask your own question
              </Link>
            </p>
          </>
        ) : (
          <div className="empty-page">
            <h1>Not a PitWall answer</h1>
            <p>
              This link is incomplete, or someone changed it, so PitWall can&apos;t vouch for what it
              says. Ask for the link again, or <Link href="/">ask the question yourself</Link>.
            </p>
          </div>
        )}
      </main>
      <footer className="page-footer">
        Not affiliated with the FIA. Check the official documents before relying on an answer.
      </footer>
    </div>
  );
}
