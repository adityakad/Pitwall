import type { Metadata } from "next";
import Link from "next/link";
import { cache } from "react";
import { AnswerView } from "@/components/AnswerView";
import { PageHeader } from "@/components/PageHeader";
import { formatDay } from "@/lib/answerText";
import { asResponse, openShared, openSoon } from "@/lib/shared";

export const dynamic = "force-dynamic";

type Props = { params: Promise<{ token: string }> };

const open = cache(openShared);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const shared = await openSoon((await params).token);
  const title = shared?.question ?? "An answer from the F1 regulations";
  const description = shared?.answer.slice(0, 200) ?? "With the exact article, quoted word for word.";
  return { title: `${title} · PitWall`, description, openGraph: { title, description, type: "article", siteName: "PitWall" } };
}

export default async function SharedAnswerPage({ params }: Props) {
  const shared = await open((await params).token);
  return (
    <div className="page">
      <PageHeader />
      <main id="content" className="page-main shared">
        {shared ? (
          <>
            <h1>{shared.question}</h1>
            <p className="shared-from">
              Answered by PitWall on{" "}
              <time dateTime={shared.answered_on}>{formatDay(shared.answered_on)}</time>.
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
