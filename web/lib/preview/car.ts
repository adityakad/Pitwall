// The car in its boxes as a picture, for the preview image of /car.

import car from "@/public/car.json";
import type { CarFile } from "@/lib/car";
import { type Vec3, carStrokes } from "@/lib/scene/car";
import { toScene } from "@/lib/scene/garage";
import { type Frame, projectPoint, viewMatrix } from "@/lib/scene/renderer";

const file = car as unknown as CarFile;

export function carPicture(width: number, height: number): string {
  const camera = { yaw: 0.72, pitch: 0.26, distance: 6.4, target: [0.1, 0.42, 0] as Vec3, shift: [0, 0] as [number, number] };
  const matrix = viewMatrix(camera);
  const path = (points: Vec3[]) =>
    points.map((p, i) => `${i ? "L" : "M"}${projectPoint(matrix, camera as unknown as Frame, width, height, p).slice(0, 2).map((n) => n.toFixed(1)).join(" ")}`).join("");
  const draw = (d: string, colour: string, size: number, opacity: number) =>
    `<path d="${d}" fill="none" stroke="${colour}" stroke-width="${size}" stroke-opacity="${opacity}" stroke-linejoin="round"/>`;
  const [first] = Object.values(file.seasons);
  const lines = (shape: number) => {
    const { v, e } = file.pictures[shape];
    return e.map((line) => path(line.map((i) => toScene(v.slice(i * 3, i * 3 + 3))))).join("");
  };
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">`,
    draw(carStrokes().map((s) => path(s.points)).join(""), "#ecece6", 0.8, 0.5),
    draw(first.boxes.map((b) => lines(b.shape)).join(""), "#4b9dff", 1.6, 0.85),
    "</svg>",
  ].join("");
}
