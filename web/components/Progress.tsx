import type { Passage, Stage } from "@/lib/types";
import { StartLights } from "./StartLights";

export interface PendingState {
  stage: Stage | null;
  rewritten: string | null;
  passages: Passage[];
}

const STAGES: Record<Stage, { label: string; lights: number }> = {
  condensing: { label: "Reading your follow-up", lights: 1 },
  retrieving: { label: "Searching the regulations", lights: 2 },
  generating: { label: "Writing the answer", lights: 4 },
  searching_again: { label: "Not in these. Searching again in the rulebook's words", lights: 3 },
  verifying: { label: "Checking every quote", lights: 5 },
};

export function Progress({ state }: { state: PendingState }) {
  const { label, lights } = state.stage ? STAGES[state.stage] : { label: "Sending your question", lights: 1 };
  const articles = [...new Set(state.passages.map((p) => p.article_id))];
  return (
    <div className="progress">
      <StartLights lit={lights} />
      <p className="stage" role="status">
        {label}
      </p>
      {state.rewritten && <p className="detail">Read as: {state.rewritten}</p>}
      {articles.length > 0 && (
        <p className="detail">
          Found {articles.map((a) => (a.startsWith("Appendix") ? a : `Art. ${a}`)).join(", ")}
        </p>
      )}
    </div>
  );
}
