// The preview images of the daily question: its question mark of points, as a picture.

import { lettersFrom } from "@/lib/daily/letters";
import { projectPoint, viewMatrix, type Frame } from "@/lib/scene/renderer";
import { INK, headline, previewImage } from "./image";

// The question mark of app/fonts/archivo-wide-800.woff: the server has no canvas to draw it on.
const OUTLINE =
  "M256 240V281Q256 306 269 326Q282 346 303 362.5Q324 379 347 394.5Q370 410 391 425.5Q412 441 425 459Q438 477 438 499Q438 514 432 527Q426 540 413.5 550Q401 560 380.5 566Q360 572 330 572Q293 572 269.5 563.5Q246 555 233.5 541Q221 527 216.5 511.5Q212 496 212 481Q212 474 212 467.5Q212 461 213 454H43Q42 462 40.5 471Q39 480 39 491Q39 526 52.5 557.5Q66 589 91.5 615Q117 641 154.5 660Q192 679 240 689Q288 699 347 699Q402 699 447.5 690Q493 681 527.5 664Q562 647 585.5 623.5Q609 600 620.5 570.5Q632 541 632 508Q632 469 617.5 440.5Q603 412 580 390.5Q557 369 531 352Q505 335 482 320.5Q459 306 444.5 291Q430 276 430 259V240ZM243 0V176H446V0Z";

type Point = [number, number];

/** The outline as polygons, its curves in short straight pieces. */
function polygons(path: string): Point[][] {
  const shapes: Point[][] = [];
  let shape: Point[] = [];
  let [x, y] = [0, 0];
  for (const [, command, rest] of path.matchAll(/([MVHQZ])([^MVHQZ]*)/g)) {
    const n = rest.trim().split(" ").map(Number);
    if (command === "M") shapes.push((shape = []));
    if (command === "Q") {
      for (let k = 1; k <= 6; k++) {
        const [t, s] = [k / 6, 1 - k / 6];
        shape.push([s * s * x + 2 * s * t * n[0] + t * t * n[2], s * s * y + 2 * s * t * n[1] + t * t * n[3]]);
      }
      [x, y] = [n[2], n[3]];
    } else if (command !== "Z") {
      [x, y] = command === "M" ? [n[0], n[1]] : command === "H" ? [n[0], y] : [x, n[0]];
      shape.push([x, y]);
    }
  }
  return shapes;
}

function mask(width: number, height: number): Uint8Array {
  const drawn = new Uint8Array(width * height);
  const scale = 700 / height;
  for (const shape of polygons(OUTLINE)) {
    for (let row = 0; row < height; row++) {
      const y = 700 - (row + 0.5) * scale;
      const crossings = shape
        .flatMap(([x1, y1], i) => {
          const [x2, y2] = shape[(i + 1) % shape.length];
          return y1 > y !== y2 > y ? [(x1 + ((y - y1) / (y2 - y1)) * (x2 - x1)) / scale] : [];
        })
        .sort((a, b) => a - b);
      for (let i = 0; i + 1 < crossings.length; i += 2) drawn.fill(255, row * width + Math.round(crossings[i]), row * width + Math.round(crossings[i + 1]));
    }
  }
  return drawn;
}

/** A question mark of points, turned a little, `size` pixels square. */
export function questionMark(size: number, count = 7000): string {
  const { points } = lettersFrom(mask(330, 350), 330, 350, count)!;
  const matrix = viewMatrix({ yaw: -0.42, pitch: 0.06, distance: 2.35, target: [0, 0, 0] });
  const frame = { shift: [0, 0] } as unknown as Frame;
  const dots = Array.from({ length: count }, (_, i) => {
    const [x, y] = projectPoint(matrix, frame, size, size, points, i * 4);
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="1.1" fill-opacity="${(points[i * 4 + 3] * 0.9).toFixed(2)}"/>`;
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" fill="${INK.text}">${dots.join("")}</svg>`;
}

/** The question beside its mark, with the choices if there are any. */
export function dailyPreview(text: string, below: string[] | string) {
  const size = 520;
  const picture = `data:image/svg+xml;base64,${Buffer.from(questionMark(size)).toString("base64")}`;
  const { fontSize } = headline(text);
  return previewImage([
    <img key="mark" src={picture} width={size} height={size} alt="" style={{ position: "absolute", left: 706, top: 62 }} />,
    <div key="text" style={{ position: "absolute", left: 64, top: 124, width: 690, display: "flex", flexDirection: "column" }}>
      <div style={{ display: "flex", fontFamily: "Wide", fontSize: fontSize * 0.98, lineHeight: 1.08, letterSpacing: -2 }}>{text}</div>
      {typeof below === "string" ? (
        <div style={{ display: "flex", marginTop: 26, fontSize: 29, lineHeight: 1.35, color: INK.muted }}>{below}</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-start", marginTop: 22 }}>
          {below.map((choice) => (
            <div key={choice} style={{ display: "flex", marginTop: 12, padding: "9px 20px 11px", border: "2px solid #3a4149", borderRadius: 7, fontSize: 28 }}>
              {choice}
            </div>
          ))}
        </div>
      )}
    </div>,
  ]);
}
