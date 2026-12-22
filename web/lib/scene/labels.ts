// Place labels beside their points on screen without covering each other.

export interface Label {
  x: number; // the point
  y: number;
  width: number;
  height: number;
}

export interface Bounds {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

/** Top-left corner for each label, `offset` px beside its point, in the order given: earlier
 * labels keep the better place. */
export function placeLabels(labels: Label[], bounds: Bounds, offset = 16, gap = 6): [number, number][] {
  const placed: { x: number; y: number; width: number; height: number }[] = [];
  return labels.map(({ x, y, width, height }) => {
    const fitsRight = x + offset + width <= bounds.right;
    const left = Math.max(bounds.left, Math.min(bounds.right - width, fitsRight ? x + offset : x - offset - width));
    const wanted = y - height / 2;
    const free = (top: number) =>
      top >= bounds.top &&
      top + height <= bounds.bottom &&
      placed.every((p) => left >= p.x + p.width + gap || p.x >= left + width + gap || top >= p.y + p.height + gap || p.y >= top + height + gap);
    // nearest free place above or below the point
    let top = Math.min(Math.max(wanted, bounds.top), bounds.bottom - height);
    for (let move = 0; move < bounds.bottom - bounds.top; move += 4) {
      const spot = [top + move, top - move].find(free);
      if (spot !== undefined) {
        top = spot;
        break;
      }
    }
    placed.push({ x: left, y: top, width, height });
    return [left, top];
  });
}
