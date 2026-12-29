"use client";

import { useEffect, useRef } from "react";
import { type Board, COLS, ROWS, painter, turn } from "@/lib/legal/matrix";

const TURN = 0.55; // seconds from one board to the next
const WAVES = 4.8; // seconds that a flag waves before it hangs still: nothing moves for longer unasked
const FRAME = 1000 / 30;

/** A light panel beside the track. What it says is said in words next to it. `busy`: the flag
 * waves for as long as something is being worked out. */
export function LightPanel({ board, busy = false }: { board: Board; busy?: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const show = useRef<(board: Board, busy: boolean) => void>(undefined);

  useEffect(() => {
    const stop = start(canvas.current!, (to) => (show.current = to));
    return stop;
  }, []);
  // a new object with the same words is the same board
  const said = JSON.stringify(board);
  useEffect(() => show.current?.(JSON.parse(said) as Board, busy), [said, busy]);

  return (
    <div className="panel" data-flag={board.flag}>
      <canvas ref={canvas} aria-hidden="true" />
    </div>
  );
}

function start(canvas: HTMLCanvasElement, ready: (show: (board: Board, busy: boolean) => void) => void): () => void {
  const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  const context = canvas.getContext("2d");
  if (!context) {
    ready(() => {});
    return () => {};
  }
  // one pixel per lamp, enlarged when it is shown
  const lamps = document.createElement("canvas");
  const small = lamps.getContext("2d")!;
  let size = { cols: 0, rows: 0 };
  let image: ImageData;
  let now: Uint8ClampedArray;
  let before: Uint8ClampedArray;
  let grid: CanvasPattern | null = null; // the housing: black, with a round hole for each lamp

  let shown: Board | null = null;
  let paint: ReturnType<typeof painter> | null = null;
  let working = false;
  let since = 0; // when this board came up, ms
  let takes = TURN;
  let raf = 0;
  let last = 0;

  function measure() {
    // whole pixels per lamp, or the grid would shimmer; more lamps take up the rest
    const density = window.devicePixelRatio || 1;
    const { clientWidth, clientHeight } = canvas.parentElement!;
    const [width, height] = [clientWidth * density, clientHeight * density];
    const pitch = Math.max(1, Math.floor(Math.min(width / COLS, height / ROWS)));
    size = { cols: Math.max(COLS, Math.floor(width / pitch)), rows: Math.max(ROWS, Math.floor(height / pitch)) };
    [lamps.width, lamps.height] = [size.cols, size.rows];
    image = small.createImageData(size.cols, size.rows);
    [now, before] = [new Uint8ClampedArray(image.data.length), new Uint8ClampedArray(image.data.length)];
    if (shown) paint = painter(shown, size);
    [canvas.width, canvas.height] = [size.cols * pitch, size.rows * pitch];
    canvas.style.width = `${canvas.width / density}px`;
    const hole = document.createElement("canvas");
    hole.width = hole.height = pitch;
    const h = hole.getContext("2d")!;
    h.fillStyle = "#0c0d0f";
    h.fillRect(0, 0, pitch, pitch);
    h.globalCompositeOperation = "destination-out";
    h.beginPath();
    h.arc(pitch / 2, pitch / 2, pitch * 0.42, 0, Math.PI * 2);
    h.fill();
    grid = context!.createPattern(hole, "repeat");
  }

  function draw(time: number) {
    if (!paint) return;
    const seconds = still ? 0.8 : (time - since) / 1000;
    paint(seconds, now);
    const share = still ? 1 : Math.min(1, seconds / takes);
    for (let i = 0; i < size.cols * size.rows; i++) {
      const at = turn(i, size.cols);
      const from = share >= at || share === 1 ? now : before;
      const changes = Math.abs(now[i * 4] - before[i * 4]) + Math.abs(now[i * 4 + 1] - before[i * 4 + 1]) > 60;
      const edge = changes && share < 1 && share >= at && share - at < 0.09 ? 1.9 : 1; // it flares as it changes
      for (let c = 0; c < 3; c++) image.data[i * 4 + c] = from[i * 4 + c] * edge;
      image.data[i * 4 + 3] = 255;
    }
    small.putImageData(image, 0, 0);
    const c = context!;
    c.globalCompositeOperation = "source-over";
    c.globalAlpha = 1;
    c.imageSmoothingEnabled = false;
    c.drawImage(lamps, 0, 0, canvas.width, canvas.height);
    c.fillStyle = grid!;
    c.fillRect(0, 0, canvas.width, canvas.height);
    // light spills over from lamp to lamp
    c.globalCompositeOperation = "lighter";
    c.globalAlpha = 0.24;
    c.imageSmoothingEnabled = true;
    c.drawImage(lamps, 0, 0, canvas.width, canvas.height);
  }

  function frame(time: number) {
    raf = 0;
    if (time - last >= FRAME - 2) {
      last = time;
      draw(time);
    }
    if (working || time - since < WAVES * 1000) raf = requestAnimationFrame(frame);
  }
  const wake = () => {
    if (still) draw(0);
    else if (!raf) raf = requestAnimationFrame(frame);
  };

  const resize = new ResizeObserver(() => {
    measure();
    draw(still ? 0 : performance.now());
  });
  measure();
  resize.observe(canvas.parentElement!);
  ready((board, busy) => {
    before.set(now);
    working = busy;
    shown = board;
    paint = painter(board, size);
    since = performance.now();
    takes = board.align === "left" ? 0.12 : TURN; // it keeps up with whoever is typing
    wake();
    canvas.dataset.drawn = "yes";
  });
  return () => {
    cancelAnimationFrame(raf);
    resize.disconnect();
  };
}
