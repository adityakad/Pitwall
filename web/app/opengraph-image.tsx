import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { INK, SIZE, previewImage } from "@/lib/preview/image";

export const alt = "PitWall: a Formula 1 car drawn from the lines of its own rulebook";
export const size = SIZE;
export const contentType = "image/png";

export default async function Image() {
  const car = await readFile(join(process.cwd(), "assets/car.jpg"), "base64");
  return previewImage(
    <>
      <div style={{ position: "absolute", left: 120, top: 128, width: 1080, height: 480, display: "flex", overflow: "hidden" }}>
        <img src={`data:image/jpeg;base64,${car}`} width={1080} height={567} alt="" />
      </div>
      <div style={{ position: "absolute", left: 64, top: 104, display: "flex", fontFamily: "Wide", fontSize: 66, lineHeight: 1.05, letterSpacing: -2.6 }}>
        This car is made of rules.
      </div>
      <div style={{ position: "absolute", left: 64, bottom: 44, width: 520, display: "flex", fontSize: 28, lineHeight: 1.35, color: INK.muted }}>
        Ask the F1 regulations for 2026 and 2027. Every answer quotes the exact article.
      </div>
    </>,
  );
}
