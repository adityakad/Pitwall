// The light panel beside the track, as dots: letters, flags, and what stands on it at a moment.
// Nothing here draws: the page paints it on a canvas (components/LightPanel), link previews as SVG.

export const COLS = 168;
export const ROWS = 44;
/** A panel can have more lamps than the letters need, to fill the space it has. */
export interface Size {
  cols: number;
  rows: number;
}
const SIZE: Size = { cols: COLS, rows: ROWS };

/** Letters of 5 by 7 dots, a number per row, its bits from left to right. */
const FONT: Record<string, string> = {
  A: "0e11111f111111", B: "1e11111e11111e", C: "0e11101010110e", D: "1e11111111111e", E: "1f10101e10101f",
  F: "1f10101e101010", G: "0e11101711110f", H: "1111111f111111", I: "0e04040404040e", J: "0702020202120c",
  K: "11121418141211", L: "1010101010101f", M: "111b1515111111", N: "11191915131311", O: "0e11111111110e",
  P: "1e11111e101010", Q: "0e11111115120d", R: "1e11111e141211", S: "0f10100e01011e", T: "1f040404040404",
  U: "1111111111110e", V: "11111111110a04", W: "1111111515150a", X: "11110a040a1111", Y: "1111110a040404",
  Z: "1f01020408101f",
  0: "0e11131519110e", 1: "040c040404040e", 2: "0e11010204081f", 3: "1f02040201110e", 4: "02060a121f0202",
  5: "1f101e0101110e", 6: "0608101e11110e", 7: "1f010204080808", 8: "0e11110e11110e", 9: "0e11110f01020c",
  ".": "00000000000c0c", ",": "000000000c0408", ":": "000c0c000c0c00", ";": "000c0c000c0408", "!": "04040404000004",
  "?": "0e110102040004", "'": "0c040800000000", '"': "0a0a0000000000", "-": "0000001f000000", "/": "00010204081000",
  "(": "02040808080402", ")": "08040202020408", "&": "0c12140815120d", "+": "0004041f040400", "%": "18190204081303",
  "·": "0000000c0c0000", "_": "0000000000001f",
};
const WIDTH = 5;
const HEIGHT = 7;

/** Capitals that the font has: "Fermé’s" -> "FERME'S". */
export const lettering = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/[–—]/g, "-")
    .toUpperCase();

export interface Bitmap {
  width: number;
  height: number;
  on: Uint8Array;
}

function plain(text: string): Bitmap {
  const letters = [...lettering(text)];
  const width = Math.max(0, letters.length * (WIDTH + 1) - 1);
  const on = new Uint8Array(width * HEIGHT);
  letters.forEach((letter, i) => {
    const rows = FONT[letter];
    if (!rows) return;
    for (let y = 0; y < HEIGHT; y++) {
      const bits = parseInt(rows.slice(y * 2, y * 2 + 2), 16);
      for (let x = 0; x < WIDTH; x++) if (bits & (1 << (WIDTH - 1 - x))) on[y * width + i * (WIDTH + 1) + x] = 1;
    }
  });
  return { width, height: HEIGHT, on };
}

/** Two or three times as large, with the stairs on slanted strokes filled in, by the Scale2x and
 * Scale3x rules of old game consoles. Those also round off corners, which makes a D an O: here
 * dots are only added. */
function enlarged({ width, height, on }: Bitmap, by: 2 | 3): Bitmap {
  const out = { width: width * by, height: height * by, on: new Uint8Array(width * height * by * by) };
  const at = (x: number, y: number) => (x < 0 || y < 0 || x >= width || y >= height ? 0 : on[y * width + x]);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const e = at(x, y);
      const [a, b, c] = [at(x - 1, y - 1), at(x, y - 1), at(x + 1, y - 1)];
      const [d, f] = [at(x - 1, y), at(x + 1, y)];
      const [g, h, i] = [at(x - 1, y + 1), at(x, y + 1), at(x + 1, y + 1)];
      const [nw, ne] = [d === b && d !== h && b !== f, b === f && b !== d && f !== h];
      const [sw, se] = [h === d && h !== f && d !== b, f === h && f !== b && h !== d];
      const block =
        by === 2
          ? [nw ? d : e, ne ? f : e, sw ? d : e, se ? f : e]
          : [
              nw ? d : e, (nw && e !== c) || (ne && e !== a) ? b : e, ne ? f : e,
              (sw && e !== a) || (nw && e !== g) ? d : e, e, (ne && e !== i) || (se && e !== c) ? f : e,
              sw ? d : e, (se && e !== g) || (sw && e !== i) ? h : e, se ? f : e,
            ];
      block.forEach((dot, k) => (out.on[(y * by + Math.floor(k / by)) * out.width + x * by + (k % by)] = e || dot));
    }
  }
  return out;
}

export function letters(text: string, size: 1 | 2 | 3): Bitmap {
  const small = plain(text);
  return size === 1 ? small : enlarged(small, size);
}

export type Flag = "none" | "white" | "yellow" | "green" | "red" | "blue" | "chequered";

export interface Board {
  flag: Flag;
  lines: { text: string; size: 1 | 2 | 3 }[];
  align?: "left";
}

/** How many letters of the smallest size fit on a line. */
export const LINE = Math.floor((COLS - 4) / (WIDTH + 1));

/** The dots that letters are made of. Lines stand in the middle, a gap between them. */
export function letterDots({ lines, align }: Board, { cols, rows } = SIZE): Uint8Array {
  const dots = new Uint8Array(cols * rows);
  // what is being written runs up the panel: its last lines stay
  const pictures = (align === "left" ? lines.slice(-Math.floor((rows - 4 + 3) / (HEIGHT + 3))) : lines).map(({ text, size }) => letters(text, size));
  const gap = lines.every((l) => l.size === 1) ? 3 : 5;
  const height = pictures.reduce((sum, p) => sum + p.height, 0) + gap * (lines.length - 1);
  let top = align === "left" ? 4 : Math.max(0, Math.round((rows - height) / 2));
  for (const { width, height: tall, on } of pictures) {
    const left = align === "left" ? 4 : Math.round((cols - width) / 2);
    for (let y = 0; y < tall && top + y < rows; y++) {
      for (let x = 0; x < width; x++) {
        if (on[y * width + x] && left + x >= 0 && left + x < cols) dots[(top + y) * cols + left + x] = 1;
      }
    }
    top += tall + gap;
  }
  return dots;
}

type Rgb = [number, number, number];
const OFF: Rgb = [27, 29, 33]; // a lamp that is out
const WHITE: Rgb = [255, 250, 236];
const AMBER: Rgb = [255, 178, 36];
const FLAGS: Record<Exclude<Flag, "none" | "chequered">, Rgb> = {
  white: [236, 236, 228],
  yellow: [255, 206, 0],
  green: [0, 214, 96],
  red: [255, 34, 20],
  blue: [30, 112, 255],
};
/** Dark letters on a light flag, white ones on a dark flag. */
const DARK_LETTERS = new Set<Flag>(["yellow", "white"]);

/** Everything within one dot of a letter: left dark, so that the flag doesn't swallow it. */
function halo(dots: Uint8Array, { cols, rows }: Size): Uint8Array {
  const near = new Uint8Array(dots.length);
  dots.forEach((on, i) => {
    if (!on) return;
    const [x, y] = [i % cols, Math.floor(i / cols)];
    for (let dy = -1; dy <= 1; dy++) {
      for (let dx = -1; dx <= 1; dx++) {
        if (x + dx >= 0 && x + dx < cols && y + dy >= 0 && y + dy < rows) near[(y + dy) * cols + x + dx] = 1;
      }
    }
  });
  return near;
}

/** How the panel looks `seconds` after the flag began to wave: red, green and blue of each dot. */
export function painter(board: Board, size = SIZE): (seconds: number, into?: Uint8ClampedArray) => Uint8ClampedArray {
  const { cols, rows } = size;
  const dots = letterDots(board, size);
  const dark = DARK_LETTERS.has(board.flag);
  const around = board.flag === "none" ? dots : halo(dots, size);
  const ink = board.flag === "none" ? AMBER : WHITE;
  return (seconds, into = new Uint8ClampedArray(cols * rows * 4)) => {
    for (let y = 0; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        const i = y * cols + x;
        let colour = OFF;
        let light = 1;
        if (dots[i] && !dark) colour = ink;
        else if (board.flag !== "none" && !(dark ? dots[i] : around[i])) {
          // cloth: waves run away from the pole, and grow on the way
          const far = 0.35 + (0.65 * x) / cols;
          const wave = Math.sin(x * 0.115 - seconds * 4.2 + y * 0.05) * far;
          const fold = Math.sin(x * 0.047 - seconds * 2.6 - y * 0.09 + 1.7) * far;
          light = (dark ? 0.8 : 0.42) + 0.2 * wave + (dark ? 0.08 : 0.13) * fold;
          if (board.flag === "chequered") {
            const sway = 2.4 * wave;
            const square = (Math.floor((x + 400) / 11) + Math.floor((y + sway + 400) / 11)) % 2;
            colour = square ? FLAGS.white : OFF;
            light = square ? 0.13 + 0.07 * wave : 1;
          } else colour = FLAGS[board.flag];
        }
        for (let c = 0; c < 3; c++) into[i * 4 + c] = colour === OFF ? OFF[c] : Math.max(OFF[c], colour[c] * light);
        into[i * 4 + 3] = 255;
      }
    }
    return into;
  };
}

/** When a dot changes from one board to the next, from 0 to 1: a sweep from left to right with a
 * ragged edge. */
export function turn(i: number, cols = COLS): number {
  const [x, y] = [i % cols, Math.floor(i / cols)];
  const noise = Math.abs(Math.sin(x * 12.9898 + y * 78.233) * 43758.5453) % 1;
  return (x / cols) * 0.72 + noise * 0.28;
}
