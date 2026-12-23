import { INK, SIZE, previewImage } from "@/lib/preview/image";

export const alt = "Forty minutes to lights out: the start of a race, by the rules";
export const size = SIZE;
export const contentType = "image/png";

export default async function Image() {
  return previewImage(
    <div style={{ position: "absolute", left: 64, right: 64, top: 124, display: "flex", flexDirection: "column" }}>
      <div style={{ display: "flex", fontFamily: "Wide", fontSize: 92, letterSpacing: -4 }}>Forty minutes</div>
      <div style={{ display: "flex", marginTop: -14, fontFamily: "Wide", fontSize: 92, letterSpacing: -4 }}>to lights out</div>
      <div style={{ display: "flex", marginTop: 34 }}>
        {[1, 2, 3, 4, 5].map((n) => (
          <div key={n} style={{ width: 92, height: 92, marginRight: 24, borderRadius: 46, background: INK.accent }} />
        ))}
      </div>
      <div style={{ display: "flex", marginTop: 34, fontSize: 29, color: INK.muted }}>
        The grid before a race, by the rules. Then the start is yours: how fast do you react?
      </div>
    </div>,
  );
}
