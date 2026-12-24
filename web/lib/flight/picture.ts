// What a scene looks like, as a list of spots on the screen. A page that goes hands over its
// picture, the page that comes says what its own will be, and lib/flight/flight.ts moves the spots
// from one to the other.

export const SPOT = 7; // x and y in CSS pixels from the element's corner, size, red, green, blue, light

export interface Picture {
  spots: Float32Array;
  lines: boolean; // spot i is line i of the rules (as in buildPoints); otherwise just spots
}

// --- from WebGL -------------------------------------------------------------------------------

/** What `link` has to be told so that a program's points can be recorded. */
export const RECORDED = ["gl_Position", "gl_PointSize", "vColor"];
const RAW = 9; // floats: position, size, colour with light

/** Runs a drawing of `count` points once more, but writes down where the graphics card puts them
 * instead of showing them. The program and its values must be the ones just drawn with. */
export function record(gl: WebGL2RenderingContext, count: number, draw: () => void): Float32Array | null {
  if (gl.isContextLost()) return null;
  const program = gl.getParameter(gl.CURRENT_PROGRAM) as WebGLProgram;
  if (gl.getProgramParameter(program, gl.TRANSFORM_FEEDBACK_VARYINGS) !== RECORDED.length) return null;
  const buffer = gl.createBuffer();
  const feedback = gl.createTransformFeedback();
  const raw = new Float32Array(count * RAW);
  gl.bindTransformFeedback(gl.TRANSFORM_FEEDBACK, feedback);
  gl.bindBufferBase(gl.TRANSFORM_FEEDBACK_BUFFER, 0, buffer);
  gl.bufferData(gl.TRANSFORM_FEEDBACK_BUFFER, raw.byteLength, gl.STREAM_READ);
  gl.enable(gl.RASTERIZER_DISCARD);
  gl.beginTransformFeedback(gl.POINTS);
  draw();
  gl.endTransformFeedback();
  gl.disable(gl.RASTERIZER_DISCARD);
  gl.bindBufferBase(gl.TRANSFORM_FEEDBACK_BUFFER, 0, null);
  gl.bindTransformFeedback(gl.TRANSFORM_FEEDBACK, null);
  gl.bindBuffer(gl.COPY_READ_BUFFER, buffer);
  gl.getBufferSubData(gl.COPY_READ_BUFFER, 0, raw);
  gl.bindBuffer(gl.COPY_READ_BUFFER, null);
  gl.deleteBuffer(buffer);
  gl.deleteTransformFeedback(feedback);
  return raw;
}

export interface Canvas {
  width: number; // CSS pixels
  height: number;
  ratio: number; // device pixels in one of them
}

/** Recorded points as spots. `order[i]`: the line that point i stands for. `shade`: how much of
 * the light a place on the canvas lets through, from its left edge (0) to its right (1). */
export function spotsFrom(raw: Float32Array, { width, height, ratio }: Canvas, order?: ArrayLike<number>, shade?: (x: number) => number): Float32Array {
  const count = raw.length / RAW;
  const spots = new Float32Array(count * SPOT);
  for (let i = 0; i < count; i++) {
    const from = i * RAW;
    const to = (order ? order[i] : i) * SPOT;
    const w = raw[from + 3];
    const [x, y] = [(raw[from] / w + 1) / 2, (1 - raw[from + 1] / w) / 2];
    const seen = x >= 0 && x <= 1 && y >= 0 && y <= 1;
    // what the canvas cuts off can't be seen; it waits near the edge, not all in one place
    const [aside, up] = seen ? [0, 0] : [((i * 0.618034) % 1) - 0.5, ((i * 0.754878) % 1) - 0.5];
    spots[to] = (Math.min(1.15, Math.max(-0.15, x)) + aside * 0.3) * width;
    spots[to + 1] = (Math.min(1.15, Math.max(-0.15, y)) + up * 0.6) * height;
    spots[to + 2] = raw[from + 4] / ratio;
    for (let k = 0; k < 3; k++) spots[to + 3 + k] = raw[from + 5 + k];
    spots[to + 6] = seen ? raw[from + 8] * (shade ? shade(x) : 1) : 0;
  }
  return spots;
}

export function joined(lists: Float32Array[]): Float32Array {
  const out = new Float32Array(lists.reduce((n, l) => n + l.length, 0));
  let at = 0;
  for (const list of lists) {
    out.set(list, at);
    at += list.length;
  }
  return out;
}

// --- two pictures ---------------------------------------------------------------------------------

export interface Pair {
  from: Float32Array;
  to: Float32Array;
  count: number;
  lines: boolean;
}

const VISIBLE = 0.004;

/** Who flies where. Between two pictures of the lines, each line goes to its own place. Otherwise
 * the visible spots share out the places in order; where several leave from one place, or arrive at
 * one, a single one of them has the light, so both pictures look exactly as they should. */
export function pair(a: Picture, b: Picture): Pair {
  if (a.lines && b.lines && a.spots.length === b.spots.length) {
    return { from: a.spots, to: b.spots, count: a.spots.length / SPOT, lines: true };
  }
  const [left, right] = [visible(a.spots), visible(b.spots)];
  const count = Math.max(left.length, right.length);
  const [from, to] = [spread(a.spots, left, count), spread(b.spots, right, count)];
  // nothing to be seen on one side: come up, or go out, on the spot
  if (!left.length) from.set(dark(to));
  if (!right.length) to.set(dark(from));
  return { from, to, count, lines: false };
}

function visible(spots: Float32Array): number[] {
  const out: number[] = [];
  for (let i = 0; i < spots.length / SPOT; i++) if (spots[i * SPOT + 6] > VISIBLE) out.push(i);
  return out;
}

function spread(spots: Float32Array, chosen: number[], count: number): Float32Array {
  const out = new Float32Array(count * SPOT);
  if (!chosen.length) return out;
  let before = -1;
  for (let i = 0; i < count; i++) {
    const at = Math.floor((i * chosen.length) / count);
    out.set(spots.subarray(chosen[at] * SPOT, (chosen[at] + 1) * SPOT), i * SPOT);
    if (at === before) out[i * SPOT + 6] = 0;
    before = at;
  }
  return out;
}

const dark = (spots: Float32Array) => spots.map((v, i) => (i % SPOT === 6 ? 0 : v));

/** The way from one picture to the other: its direction, and where along it the first spots leave.
 * They go in a wave, the nearest first. */
export function wind({ from, to, count }: Pair, a: readonly number[], b: readonly number[]): [x: number, y: number, first: number, length: number] {
  const middle = (spots: Float32Array, [left, top]: readonly number[]) => {
    let [x, y, all] = [0, 0, 1e-6];
    for (let i = 0; i < count; i++) {
      const light = spots[i * SPOT + 6];
      x += spots[i * SPOT] * light;
      y += spots[i * SPOT + 1] * light;
      all += light;
    }
    return [x / all + left, y / all + top];
  };
  const [p, q] = [middle(from, a), middle(to, b)];
  const [dx, dy] = [q[0] - p[0], q[1] - p[1]];
  const far = Math.hypot(dx, dy);
  const [x, y] = far > 40 ? [dx / far, dy / far] : [0.94, -0.34]; // the same place: sweep across it
  let [low, high] = [Infinity, -Infinity];
  for (let i = 0; i < count; i++) {
    if (from[i * SPOT + 6] <= VISIBLE) continue;
    const at = (from[i * SPOT] + a[0]) * x + (from[i * SPOT + 1] + a[1]) * y;
    low = Math.min(low, at);
    high = Math.max(high, at);
  }
  return low < high ? [x, y, high, low - high] : [x, y, 0, 1];
}
