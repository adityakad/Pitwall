import { labelFor } from "@/lib/atlas";
import { INK, SIZE, drawable, headline, previewImage } from "@/lib/preview/image";
import { mapPicture } from "@/lib/preview/map";
import { placeLabels } from "@/lib/scene/labels";
import { yearLabel } from "@/lib/season";
import { openSoon } from "@/lib/shared";

export const alt = "The question, and the rules that answer it, on PitWall's map of the regulations";
export const size = SIZE;
export const contentType = "image/png";

const LABEL = { height: 44, letter: 13.4, padding: 28 };

export default async function Image({ params }: { params: Promise<{ token: string }> }) {
  const shared = await openSoon((await params).token);
  const map = mapPicture(shared?.citations.map((c) => c.entry_id) ?? [], { ...SIZE, centre: [910, 300], scale: 440 });
  const labels = map.spots.slice(0, 4).map(({ entry, x, y }) => {
    const { name, year } = labelFor(entry);
    const text = year ? `${name} ${yearLabel(year).toLowerCase()}` : name;
    return { text, x, y, width: text.length * LABEL.letter + LABEL.padding, height: LABEL.height };
  });
  const places = placeLabels(labels, { left: 690, right: 1160, top: 50, bottom: 580 }, 46, 10);
  const { text, fontSize } = headline(drawable(shared?.question ?? "") ?? "An answer from the F1 regulations");
  return previewImage(
    <>
      <img src={`data:image/svg+xml;base64,${Buffer.from(map.svg).toString("base64")}`} {...SIZE} alt="" style={{ position: "absolute", left: 0, top: 0 }} />
      <div style={{ position: "absolute", left: 0, top: 0, width: 800, height: 630, display: "flex", backgroundImage: `linear-gradient(90deg, ${INK.bg} 70%, rgba(11,13,16,0))` }} />
      {labels.map((l, i) => (
        <div
          key={l.text}
          style={{
            position: "absolute", left: places[i][0], top: places[i][1], width: l.width, height: l.height,
            display: "flex", alignItems: "center", justifyContent: "center", fontSize: 25,
            color: "#e6d7ff", background: "#2a1b45", border: `1px solid ${INK.cited}`, borderRadius: 5,
          }}
        >
          {l.text}
        </div>
      ))}
      <div style={{ position: "absolute", left: 64, top: 124, width: 590, display: "flex", fontFamily: "Wide", fontSize, lineHeight: 1.1, letterSpacing: -fontSize * 0.035 }}>
        {text}
      </div>
      <div style={{ position: "absolute", left: 64, bottom: 48, width: 610, display: "flex", fontSize: 27, lineHeight: 1.35, color: INK.muted }}>
        {!shared
          ? "PitWall quotes the exact article, word for word."
          : shared.refusal_reason === "deleted_rule"
            ? "The FIA has crossed this rule out: it no longer applies."
            : shared.refused
              ? "The rules don't say, and PitWall doesn't guess."
              : "Answered from the F1 regulations, with the rule quoted word for word."}
      </div>
    </>,
    // without the answer it is a stand-in: the next one to ask may get the real picture
    shared ? { "cache-control": "public, max-age=86400" } : { "cache-control": "no-store" },
  );
}
