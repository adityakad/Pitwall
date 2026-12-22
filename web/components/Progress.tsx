import type { Passage, Stage } from "@/lib/types";

export interface PendingState {
  stage: Stage | null;
  rewritten: string | null;
  passages: Passage[];
  followUp: boolean;
}

const STEPS: { stage: Stage; label: string }[] = [
  { stage: "condensing", label: "Reading your follow-up" },
  { stage: "retrieving", label: "Searching the regulations" },
  { stage: "generating", label: "Writing the answer" },
  { stage: "verifying", label: "Checking every quote" },
];

export function Progress({ state }: { state: PendingState }) {
  const steps = state.followUp ? STEPS : STEPS.slice(1);
  const current = state.stage ? steps.findIndex((s) => s.stage === state.stage) : -1;
  const articles = [...new Set(state.passages.map((p) => p.article_id))];
  return (
    <div className="progress" role="status" aria-live="polite">
      <ol>
        {steps.map((step, i) => (
          <li key={step.stage} className={i < current ? "done" : i === current ? "active" : ""}>
            {step.label}
            {step.stage === "condensing" && state.rewritten && (
              <span className="detail">“{state.rewritten}”</span>
            )}
            {step.stage === "retrieving" && articles.length > 0 && (
              <span className="detail">found {articles.map((a) => `Art. ${a}`).join(", ")}</span>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
