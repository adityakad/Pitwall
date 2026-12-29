import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DailyPage } from "@/components/DailyPage";
import { isOpen, longDay, today } from "@/lib/daily/days";
import { FIRST, questionOf } from "@/lib/daily/questions";

type Props = { params: Promise<{ day: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { day } = await params;
  if (!isOpen(day, FIRST, today())) return {};
  return {
    title: `The question of ${longDay(day)} · PitWall`,
    description: questionOf(day).question,
    alternates: { canonical: "/daily" }, // a day's page closes after a week
  };
}

export default async function DailyOf({ params }: Props) {
  const { day } = await params;
  if (!isOpen(day, FIRST, today())) notFound();
  return <DailyPage day={day} />;
}
