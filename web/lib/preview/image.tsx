// What the preview images of links share: size, fonts, colours and the wordmark.

import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { ImageResponse } from "next/og";
import type { ReactNode } from "react";

export const SIZE = { width: 1200, height: 630 };
export const INK = { bg: "#0b0d10", text: "#ecece6", muted: "#a2a9b0", accent: "#ff4a3a", good: "#35b673", cited: "#b98cff" };

// Two cuts of app/fonts/archivo-latin.woff2: the image generator reads neither woff2 nor variable fonts.
const font = (name: string) => readFile(join(process.cwd(), "app/fonts", name));

export async function previewImage(children: ReactNode, headers?: Record<string, string>): Promise<ImageResponse> {
  const [wide, text] = await Promise.all([font("archivo-wide-800.woff"), font("archivo-500.woff")]);
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", position: "relative", background: INK.bg, color: INK.text, fontFamily: "Text" }}>
        {children}
        <div style={{ position: "absolute", left: 64, top: 48, display: "flex", fontFamily: "Wide", fontSize: 34, letterSpacing: -1 }}>
          Pit<span style={{ color: INK.accent }}>Wall</span>
        </div>
      </div>
    ),
    {
      ...SIZE,
      headers,
      fonts: [
        { name: "Wide", data: wide, weight: 800 },
        { name: "Text", data: text, weight: 500 },
      ],
    },
  );
}

/** The text without emoji, or null when our fonts lack a letter of it. The generator would ask
 * outside services for whatever is missing, which tells them the question, and fails without them. */
export function drawable(text: string): string | null {
  const plain = text.replace(/[\p{Extended_Pictographic}\p{Emoji_Modifier}\p{Regional_Indicator}\u200d\ufe0f]/gu, "").replace(/\s+/g, " ").trim();
  return plain && /^[ -~\u00a1-\u00ff\u2013\u2014\u2018\u2019\u201c\u201d\u2026\u20ac]+$/.test(plain) ? plain : null;
}

/** Smaller letters for longer text. */
export function headline(text: string): { text: string; fontSize: number } {
  const short = text.length > 210 ? `${text.slice(0, 200).replace(/\s+\S*$/, "")}…` : text;
  return { text: short, fontSize: short.length <= 48 ? 62 : short.length <= 90 ? 52 : short.length <= 140 ? 43 : 35 };
}
