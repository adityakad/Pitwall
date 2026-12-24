import type { Metadata } from "next";
import { connection } from "next/server";
import { DailyPage } from "@/components/DailyPage";
import { today } from "@/lib/daily/days";

export const metadata: Metadata = {
  title: "The daily question · PitWall",
  description: "One question a day on the rules of Formula 1, and the article that settles it.",
};

export default async function Daily() {
  await connection(); // the day of the visit, not of the build
  return <DailyPage day={today()} />;
}
