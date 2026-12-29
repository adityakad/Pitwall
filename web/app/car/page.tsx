import type { Metadata } from "next";
import { CarNumbers } from "@/components/CarNumbers";
import { PageHeader } from "@/components/PageHeader";
import { type CarFile, findBox, inWords } from "@/lib/car";
import { SEASON } from "@/lib/season";
import { REPOSITORY } from "@/lib/site";
import car from "@/public/car.json";

const file = car as unknown as CarFile;
const numbers = inWords(file);
const seasons = Object.keys(numbers).map(Number);

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

const one = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { box: slug } = await searchParams;
  const box = findBox(numbers[SEASON].boxes, one(slug));
  return {
    title: box ? `${box.name}: the box it has to fit in · PitWall` : "The car in numbers · PitWall",
    description: "How long, wide, high and heavy a Formula 1 car may be, and every box it has to fit in, built from the FIA's own instructions.",
  };
}

export default async function CarPage({ searchParams }: Props) {
  const query = await searchParams;
  const asked = Number(one(query.season));
  const season = seasons.includes(asked) ? asked : SEASON;
  const box = findBox(numbers[season].boxes, one(query.box));
  const view = box || one(query.view) === "boxes" ? "boxes" : "sizes";
  return (
    <div className="page car-page">
      <PageHeader />
      <main id="content">
        <CarNumbers numbers={numbers} start={{ season, view, box: box?.code ?? null }} />
      </main>
      <footer className="page-footer">
        <p>
          The car is PitWall&apos;s own drawing, and a test checks that it fits its boxes. The rules only say between which limits the cockpit and the
          engine lie; here they are halfway. The halo and a few other parts exist only as the FIA&apos;s CAD files, so they have no box here.
        </p>
        <a href={REPOSITORY}>Code on GitHub</a> · Not affiliated with the FIA.
      </footer>
    </div>
  );
}
