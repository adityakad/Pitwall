import type { Look, Rgb } from "./renderer";

/** A colour of the stylesheet, 0 to 1 per channel. */
export function readColor(style: CSSStyleDeclaration, name: string): Rgb {
  let hex = style.getPropertyValue(name).trim().slice(1);
  if (hex.length === 3) hex = [...hex].map((c) => c + c).join(""); // the build shortens #ffffff to #fff
  return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255) as Rgb;
}

/** The scene's colours, from the stylesheet: they follow the light or dark theme. */
export function readLook(el: Element): Look {
  const style = getComputedStyle(el);
  const rgb = (name: string) => readColor(style, name);
  return {
    ink: rgb("--scene-ink"),
    hot: rgb("--scene-hot"),
    found: rgb("--scene-found"),
    cited: rgb("--scene-cited"),
    ground: rgb("--scene-ground"),
    later: rgb("--scene-later"),
    glow: Number(style.getPropertyValue("--scene-glow")),
  };
}
