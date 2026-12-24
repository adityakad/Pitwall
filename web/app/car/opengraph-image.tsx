import { carPicture } from "@/lib/preview/car";
import { INK, SIZE, previewImage } from "@/lib/preview/image";

export const alt = "A Formula 1 car inside the boxes the rules make it fit in";
export const size = SIZE;
export const contentType = "image/png";

export default async function Image() {
  const [width, height] = [1200, 520];
  const picture = `data:image/svg+xml;base64,${Buffer.from(carPicture(width, height)).toString("base64")}`;
  return previewImage([
    <img key="car" src={picture} width={width} height={height} alt="" style={{ position: "absolute", left: 90, top: 130 }} />,
    <div key="text" style={{ position: "absolute", left: 64, top: 112, display: "flex", flexDirection: "column" }}>
      <div style={{ display: "flex", fontFamily: "Wide", fontSize: 84, letterSpacing: -4 }}>The car in numbers</div>
      <div style={{ display: "flex", marginTop: 6, fontSize: 29, color: INK.muted }}>Its sizes, and every box it has to fit in, built from the FIA&apos;s own steps.</div>
    </div>,
  ]);
}
