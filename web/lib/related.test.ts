import { expect, it } from "vitest";
import { placeOf } from "./related";

const boxes = (id: string) => placeOf(id)?.boxes.map((b) => [b.name, b.href]);

it("links an article to the boxes it puts something in, in its own season", () => {
  // C3.11.1 names the notch too, but only to allow another angle inside it
  expect(boxes("technical:C3.11.1")).toEqual([["Rear wing profiles", "/car?box=rw-profiles"]]);
  expect(boxes("technical:C3.7.5")?.map(([name]) => name)).toEqual(["Mirror body", "Mirror inner stay", "Mirror rear stay"]);
  expect(boxes("technical:C3.11.1@2027")).toEqual([["Rear wing profiles", "/car?box=rw-profiles&season=2027"]]);
  expect(boxes("technical:C3.5.11")).toEqual([]); // "not lie within RV-FLOOR-CORNER"
});
