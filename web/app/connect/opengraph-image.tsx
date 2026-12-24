import connect from "@/data/connect.json";
import { wave } from "@/lib/mcp";
import { INK, SIZE, previewImage } from "@/lib/preview/image";

export const alt = "The F1 rulebook in your own assistant";
export const size = SIZE;
export const contentType = "image/png";

export default async function Image() {
  const bars = wave(connect.calls[1].text.split(/\s+/), 96);
  return previewImage(
    <div style={{ position: "absolute", left: 64, right: 64, top: 124, display: "flex", flexDirection: "column" }}>
      <div style={{ display: "flex", fontFamily: "Wide", fontSize: 92, letterSpacing: -4 }}>Your assistant,</div>
      <div style={{ display: "flex", marginTop: -14, fontFamily: "Wide", fontSize: 92, letterSpacing: -4 }}>on the pit wall</div>
      <div style={{ display: "flex", alignItems: "center", height: 130, marginTop: 28 }}>
        {bars.map((bar, i) => (
          <div key={i} style={{ width: 7, height: 10 + bar.height * 120, marginRight: 4, borderRadius: 3, background: INK.cited }} />
        ))}
      </div>
      <div style={{ display: "flex", marginTop: 26, fontSize: 29, color: INK.muted }}>
        Claude, ChatGPT and code editors can look up the F1 rules themselves, word for word.
      </div>
    </div>,
  );
}
