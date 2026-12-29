import type { Metadata } from "next";
import Link from "next/link";
import { cache } from "react";
import { LegalPage } from "@/components/LegalPage";
import { PATH, TITLES, openRuling } from "@/lib/legal/ruling";
import { soon } from "@/lib/shared";

export const dynamic = "force-dynamic";

type Props = { params: Promise<{ token: string }> };

const open = cache(openRuling);

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { token } = await params;
  const shared = await soon(openRuling(token));
  const title = shared ? `${TITLES[shared.verdict.outcome]}: ${shared.verdict.incident}` : "Was that legal?";
  const description = shared?.verdict.reason ?? "The rule for it, word for word, and the penalty it carries.";
  return {
    title: `${title} · PitWall`,
    description,
    ...(!token.includes(".") && { alternates: { canonical: `${PATH}/${token}` } }),
    openGraph: { title, description, type: "article", siteName: "PitWall" },
  };
}

export default async function RulingPage({ params }: Props) {
  const { token } = await params;
  const shared = await open(token);
  if (shared) return <LegalPage key={token} opened={shared} />;
  return (
    <LegalPage>
      <div className="page-main empty-page">
        <h1>Not a PitWall verdict</h1>
        <p>
          This link is incomplete, or someone changed it, so PitWall can&apos;t vouch for what it says. Ask for the link again, or{" "}
          <Link href={PATH}>describe what happened yourself</Link>.
        </p>
      </div>
    </LegalPage>
  );
}
