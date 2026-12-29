import { openRuling } from "@/lib/legal/ruling";
import { SIZE, rulingPreview } from "@/lib/preview/panel";
import { soon } from "@/lib/shared";

export const alt = "What happened, and the verdict on a light panel beside the track";
export const size = SIZE;
export const contentType = "image/png";

export default async function Image({ params }: { params: Promise<{ token: string }> }) {
  const shared = await soon(openRuling((await params).token));
  return rulingPreview(shared?.verdict ?? null);
}
