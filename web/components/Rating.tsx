"use client";

import { type FormEvent, useState } from "react";
import { type Reason, type Verdict, rateAnswer } from "@/lib/api";

const REASONS: { key: Reason; name: string }[] = [
  { key: "incomplete", name: "It leaves something out" },
  { key: "wrong_fact", name: "It says something wrong" },
  { key: "wrong_rule", name: "It cites the wrong rule" },
];
const WHEN_REFUSED: { key: Reason; name: string }[] = [
  { key: "should_answer", name: "The rules do say this" },
  { key: "other", name: "Something else" },
];

/** "Was this right?" under an answer. A no counts at once; what was wrong can follow, and is
 * kept with it. */
export function Rating({
  share,
  refused,
  verdict,
  onVerdict,
}: {
  share: string;
  refused: boolean;
  verdict?: Verdict;
  onVerdict: (verdict: Verdict) => void;
}) {
  const [asking, setAsking] = useState(false); // what was wrong with it
  const [reason, setReason] = useState<Reason | null>(null);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  async function rate(to: Verdict, details?: { reason: Reason | null; note: string }) {
    const before = verdict;
    setProblem(null);
    setAsking(to === "wrong" && !details);
    onVerdict(to);
    try {
      await rateAnswer(share, to, details);
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "That couldn't be saved.");
      if (!details && before) onVerdict(before);
    }
  }

  function tell(event: FormEvent) {
    event.preventDefault();
    void rate("wrong", { reason, note: note.trim() });
  }

  return (
    <div className="rating">
      <div role="group" aria-label="Was this right?" className="rating-ask">
        <span>Was this right?</span>
        <button type="button" aria-pressed={verdict === "right"} onClick={() => void rate("right")}>
          Yes
        </button>
        <button type="button" aria-pressed={verdict === "wrong"} onClick={() => void rate("wrong")}>
          No
        </button>
        <span role="status" className={problem ? "problem" : undefined}>
          {problem ?? (verdict && !asking ? THANKS[verdict] : "")}
        </span>
      </div>
      {asking && (
        <form className="rating-why" onSubmit={tell}>
          <fieldset>
            <legend>What was wrong?</legend>
            {(refused ? WHEN_REFUSED : REASONS).map(({ key, name }) => (
              <label key={key}>
                <input type="radio" name={`why-${share.slice(-12)}`} checked={reason === key} onChange={() => setReason(key)} />
                {name}
              </label>
            ))}
          </fieldset>
          <label className="rating-note">
            <span className="visually-hidden">What should it say?</span>
            <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="What should it say? (optional)" />
          </label>
          <button type="submit" disabled={!reason && !note.trim()}>
            Send
          </button>
        </form>
      )}
    </div>
  );
}

const THANKS: Record<Verdict, string> = {
  right: "Thanks.",
  wrong: "Thanks. Once checked, this becomes a test question.",
};
