import { SIZE, rulingPreview } from "@/lib/preview/panel";

export const alt = "A light panel beside the track that asks: was that legal?";
export const size = SIZE;
export const contentType = "image/png";

export default function Image() {
  return rulingPreview(null);
}
