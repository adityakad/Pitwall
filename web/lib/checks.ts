// When PitWall last looked at the FIA's page. That is the daily workflow's job
// (.github/workflows/rulebooks.yml), and GitHub tells anyone when it last ran without an error.

const RUNS =
  process.env.CHECKS_URL ||
  "https://api.github.com/repos/adityakad/Pitwall/actions/workflows/rulebooks.yml/runs?status=success&per_page=1";

/** Null if GitHub doesn't say: the page is complete without it. */
export async function lastCheck(): Promise<Date | null> {
  try {
    const response = await fetch(RUNS, {
      headers: { Accept: "application/vnd.github+json" },
      next: { revalidate: 3600 },
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) return null;
    const { workflow_runs: runs } = (await response.json()) as { workflow_runs?: { run_started_at?: string }[] };
    const at = new Date(runs?.[0]?.run_started_at ?? "");
    return Number.isNaN(at.getTime()) ? null : at;
  } catch {
    return null;
  }
}

/** "31 December 2026 at 18:04 UTC" */
export const momentOf = (at: Date) =>
  `${at.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })} at ${at.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC`;
