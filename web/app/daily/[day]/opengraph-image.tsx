import { notFound } from "next/navigation";
import { isOpen, today } from "@/lib/daily/days";
import { FIRST, questionOf } from "@/lib/daily/questions";
import { dailyPreview } from "@/lib/preview/daily";
import { SIZE } from "@/lib/preview/image";

export const alt = "The question of the day, with its three choices";
export const size = SIZE;
export const contentType = "image/png";

export default async function Image({ params }: { params: Promise<{ day: string }> }) {
  const { day } = await params;
  if (!isOpen(day, FIRST, today())) notFound();
  const { question, choices } = questionOf(day);
  return dailyPreview(question, choices);
}
