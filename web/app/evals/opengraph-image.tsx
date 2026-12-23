import { evals, groups, result, tally } from "@/lib/evals";
import { INK, SIZE, previewImage } from "@/lib/preview/image";

const [right, counted] = tally(evals.questions);

export const alt = `PitWall was right ${right} times out of ${counted}`;
export const size = SIZE;
export const contentType = "image/png";

export default async function Image() {
  const asked = groups(evals.questions).flatMap((g) => g.questions).filter((q) => result(q) !== "out");
  return previewImage(
    <div style={{ position: "absolute", left: 64, right: 64, top: 128, display: "flex", flexDirection: "column" }}>
      <div style={{ display: "flex", fontFamily: "Wide", fontSize: 92, letterSpacing: -4 }}>Right {right} times</div>
      <div style={{ display: "flex", marginTop: -14, fontFamily: "Wide", fontSize: 92, letterSpacing: -4 }}>out of {counted}</div>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", marginTop: 28, width: 1080 }}>
        {asked.map((q) => (
          <div
            key={q.id}
            style={{
              width: 13,
              height: result(q) === "good" ? 32 : 54,
              marginRight: 3,
              marginTop: 8,
              borderRadius: "3px 3px 0 0",
              background: result(q) === "good" ? INK.good : INK.accent,
            }}
          />
        ))}
      </div>
      <div style={{ display: "flex", marginTop: 26, fontSize: 29, color: INK.muted }}>
        Every test question on the 2026 F1 regulations, and what went wrong.
      </div>
    </div>,
  );
}
