// Letters built of points: outlines, walls and faces of solid characters, sampled from drawn text.

import { random } from "../scene/points";

export interface Letters {
  points: Float32Array; // x, y, z, light per point; the text is 1 high and centred on 0
  aspect: number; // width over height
}

export const DEPTH = 0.22; // of the height

/** Spreads `count` points over the drawn (non-zero) pixels of a picture: more than half of them on
 * the edges, where they draw the shape, and the rest evenly over the front and the back. */
export function lettersFrom(mask: ArrayLike<number>, width: number, height: number, count: number): Letters | null {
  const inside = (x: number, y: number) => x >= 0 && y >= 0 && x < width && y < height && mask[y * width + x] > 127;
  const edge: number[] = [];
  let [left, right, top, bottom] = [width, -1, height, -1];
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (!inside(x, y)) continue;
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
      if (!inside(x - 1, y) || !inside(x + 1, y) || !inside(x, y - 1) || !inside(x, y + 1)) edge.push(y * width + x);
    }
  }
  if (!edge.length) return null;
  const tall = bottom - top + 1;
  const wide = right - left + 1;

  const next = random(7);
  const points = new Float32Array(count * 4);
  const outline = Math.round(count * 0.55);
  const put = (i: number, x: number, y: number, z: number, light: number) => {
    points.set([(x - left - wide / 2) / tall, (tall / 2 - (y - top)) / tall, z * DEPTH, light], i * 4);
  };
  for (let i = 0; i < outline; i++) {
    const at = edge[Math.floor(((i + next()) / outline) * edge.length)];
    const side = next(); // the front rim, the back rim, or the wall between them
    const z = side < 0.45 ? 0.5 : side < 0.65 ? -0.5 : next() - 0.5;
    put(i, (at % width) + next(), Math.floor(at / width) + next(), z, z === 0.5 ? 1 : 0.62 + z * 0.5);
  }
  // steps that never fall in line with each other cover the faces without clumps
  let [u, v] = [0.5, 0.5];
  for (let i = outline; i < count; ) {
    u = (u + 0.7548776662466927) % 1;
    v = (v + 0.5698402909980532) % 1;
    const [x, y] = [left + u * wide, top + v * tall];
    if (!inside(Math.floor(x), Math.floor(y))) continue;
    const front = i % 10 < 7;
    put(i++, x, y, front ? 0.5 : -0.5, front ? 0.66 : 0.3);
  }
  return { points, aspect: wide / tall };
}

/** Draws the text in the page's own typeface, at its widest and heaviest, and samples it. */
export async function letters(text: string, family: string, count: number): Promise<Letters | null> {
  const font = `800 expanded 220px ${family}`;
  await document.fonts.load(font, text).catch(() => {}); // without it, the next font in the list
  const canvas = document.createElement("canvas");
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  if (!pen) return null;
  pen.font = font;
  canvas.width = Math.ceil(pen.measureText(text).width) + 40;
  canvas.height = 300;
  pen.font = font; // a new size resets the pen
  pen.textBaseline = "alphabetic";
  pen.fillText(text, 20, 230);
  const { data } = pen.getImageData(0, 0, canvas.width, canvas.height);
  return lettersFrom(data.filter((_, i) => i % 4 === 3), canvas.width, canvas.height, count);
}
