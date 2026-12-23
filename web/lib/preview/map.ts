// The map of the rules as a picture, for the preview image of an answer: every line of the rules a
// dot, as in the app, with the articles the answer cites lit up.

import raw from "@/public/atlas.json";
import { parseAtlas, type AtlasEntry, type RawAtlas } from "@/lib/atlas";

const atlas = parseAtlas(raw as unknown as RawAtlas);

export interface MapPicture {
  svg: string;
  spots: { entry: AtlasEntry; x: number; y: number }[]; // the cited articles, on the picture
}

/** The picture around `centre`, where the cited articles end up close to. */
export function mapPicture(
  cited: string[],
  { width, height, centre, scale }: { width: number; height: number; centre: [number, number]; scale: number },
): MapPicture {
  const lit = [...new Set(cited)].flatMap((id) => {
    const index = atlas.index.get(id);
    return index === undefined ? [] : [atlas.entries[index]];
  });
  // most of the way towards the cited articles, so that there are other rules all around them
  const mean = (axis: 0 | 1) => (0.7 * lit.reduce((sum, e) => sum + e.position[axis], 0)) / (lit.length || 1);
  const [mx, my] = [mean(0), mean(1)];
  const place = (x: number, y: number): [number, number] => [centre[0] + (x - mx) * scale, centre[1] - (y - my) * scale];

  const random = seeded(7);
  const dots = (entries: AtlasEntry[]) =>
    entries
      .flatMap(({ position, lines }) => {
        const spread = (0.008 + 0.0065 * Math.cbrt(lines)) * 2; // as in lib/scene/points.ts
        return Array.from({ length: lines }, () => {
          const [x, y] = place(position[0] + gauss(random) * spread, position[1] + gauss(random) * spread);
          return x < 0 || y < 0 || x > width || y > height ? "" : `M${x.toFixed(1)} ${y.toFixed(1)}h.1`;
        });
      })
      .join("");
  const others = atlas.entries.filter((e) => !lit.includes(e));
  const path = (d: string, colour: string, size: number, opacity = 1) =>
    `<path d="${d}" stroke="${colour}" stroke-width="${size}" stroke-linecap="round" stroke-opacity="${opacity}"/>`;
  const glow = dots(lit);
  return {
    svg:
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" fill="none">` +
      path(dots(others), "#d7dce0", 2.1, 0.62) +
      path(glow, "#b98cff", 15, 0.16) +
      path(glow, "#b98cff", 5) +
      "</svg>",
    spots: lit.map((entry) => {
      const [x, y] = place(entry.position[0], entry.position[1]);
      return { entry, x, y };
    }),
  };
}

// the same picture each time
function seeded(seed: number): () => number {
  return () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
}
const gauss = (random: () => number) =>
  Math.sqrt(-2 * Math.log(random())) * Math.cos(2 * Math.PI * random());
