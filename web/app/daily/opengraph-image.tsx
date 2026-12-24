import { dailyPreview } from "@/lib/preview/daily";
import { SIZE } from "@/lib/preview/image";

export const alt = "A question mark built of points: one question a day on the rules of Formula 1";
export const size = SIZE;
export const contentType = "image/png";

export default function Image() {
  return dailyPreview("One question a day", "On the rules of Formula 1. Three choices, and the article that settles it.");
}
