// The preview image of "Was that legal?": the light panel with the verdict on it, above what happened.

import { boardOf, IDLE } from "@/lib/legal/ruling";
import { type Board, painter } from "@/lib/legal/matrix";
import type { Ruling } from "@/lib/legal/types";
import { INK, SIZE, drawable, headline, previewImage } from "./image";

const PITCH = 6;
const PANEL = { cols: 178, rows: 50 };
const STEP = 12; // colours are rounded to steps of this, so that lamps can share a path

/** The panel as an SVG. Each lamp is a line without length, with round ends. */
export function panelPicture(board: Board): string {
  const lamps = painter(board, PANEL)(0.8);
  const paths = new Map<string, string>();
  for (let i = 0; i < PANEL.cols * PANEL.rows; i++) {
    const colour = [0, 1, 2].map((c) => Math.min(255, Math.round(lamps[i * 4 + c] / STEP) * STEP)).join();
    const at = `M${((i % PANEL.cols) + 0.5) * PITCH} ${(Math.floor(i / PANEL.cols) + 0.5) * PITCH}h0`;
    paths.set(colour, (paths.get(colour) ?? "") + at);
  }
  const [width, height] = [PANEL.cols * PITCH, PANEL.rows * PITCH];
  const drawn = [...paths].map(([colour, d]) => `<path d="${d}" stroke="rgb(${colour})"/>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><rect width="100%" height="100%" fill="#060708"/><g stroke-width="${PITCH * 0.86}" stroke-linecap="round">${drawn}</g></svg>`;
}

export function rulingPreview(ruling: Ruling | null): Promise<Response> {
  const { text } = headline((ruling && drawable(ruling.incident)) || "Describe what happened, and see the rule and the penalty.");
  const svg = panelPicture(ruling ? boardOf(ruling) : IDLE);
  return previewImage(
    <>
      <div style={{ position: "absolute", left: 58, top: 112, display: "flex", border: "8px solid #060708", outline: "1px solid #3a4047" }}>
        <img src={`data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`} width={PANEL.cols * PITCH} height={PANEL.rows * PITCH} alt="" />
      </div>
      <div style={{ position: "absolute", left: 64, top: 454, width: 1070, display: "flex", fontSize: text.length > 130 ? 29 : 35, lineHeight: 1.3 }}>{text}</div>
      <div style={{ position: "absolute", left: 64, bottom: 34, width: 1070, display: "flex", fontSize: 23, color: INK.muted }}>
        {ruling ? "PitWall's reading of the rules, not a stewards' decision" : "The rule for it, quoted word for word"}
      </div>
    </>,
    // without the verdict it is a stand-in: the next one to ask may get the real picture
    ruling ? { "cache-control": "public, max-age=86400" } : { "cache-control": "no-store" },
  );
}

export { SIZE };
