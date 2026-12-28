import { describe, expect, it } from "vitest";
import { BLUE, type Sequence, judge, litAt, remark, seconds, sequence } from "./lights";
import { carGeometry, crowd, lampPoints, worldPoints } from "./renderer";
import { FORMATION, LIGHTS, STEPS, clock, clockAt, placeFrom } from "./steps";
import { CARS, GANTRY, LEAVE, YOU, carAt, lampsAt, launch, poseAt, reaction, slotX, slotZ, startAt } from "./story";

describe("the clock", () => {
  it("runs from forty minutes down to the formation lap", () => {
    expect(clock(2400)).toBe("40:00");
    expect(clock(15)).toBe("0:15");
    expect(clockAt(0)).toBe("40:00");
    expect(clockAt(0.5)).toBe("35:00");
    expect(clockAt(FORMATION)).toBe("Formation lap");
    expect(clockAt(LIGHTS)).toBe("Lights");
    const times = STEPS.filter((s) => s.at !== null).map((s) => s.at!);
    expect(times).toEqual([...times].sort((a, b) => a - b));
  });

  it("names every step without a time", () => {
    for (const step of STEPS.slice(FORMATION + 1)) expect(step.label).toBeTruthy();
  });

  it("rests while a step is being read, and never runs back", () => {
    const middles = [1000, 2000, 3000];
    expect(placeFrom(middles, 0)).toBe(0);
    expect(placeFrom(middles, 1900)).toBe(1);
    expect(placeFrom(middles, 2100)).toBe(1);
    expect(placeFrom(middles, 2500)).toBeCloseTo(1.5);
    expect(placeFrom(middles, 9999)).toBe(2);
    let before = 0;
    for (let y = 0; y < 3200; y += 10) {
      const place = placeFrom(middles, y);
      expect(place).toBeGreaterThanOrEqual(before);
      before = place;
    }
  });
});

describe("the lights", () => {
  const seq: Sequence = sequence(1000, 0.5);

  it("come on one second apart after five seconds of blue, and go out together", () => {
    expect(litAt(seq, seq.first - 1)).toBe(0);
    expect(seq.first - 1000).toBe(BLUE);
    expect([0, 1, 2, 3, 4].map((n) => litAt(seq, seq.first + n * 1000))).toEqual([1, 2, 3, 4, 5]);
    expect(litAt(seq, seq.out - 1)).toBe(5);
    expect(litAt(seq, seq.out)).toBe(0);
  });

  it("never go out before the fifth has been on for a moment, and nobody can know when", () => {
    const waits = [0, 0.3, 1].map((r) => sequence(0, r).out - (BLUE + 4000));
    expect(waits[0]).toBeGreaterThanOrEqual(300);
    expect(new Set(waits).size).toBe(3);
  });

  it("make it a false start from the third light on, as Art. B5.11.1 has it", () => {
    expect(judge(seq, seq.first - 500)).toEqual({ kind: "wait" });
    expect(judge(seq, seq.first + 1999)).toEqual({ kind: "wait" });
    expect(judge(seq, seq.first + 2000)).toEqual({ kind: "false", lit: 3 });
    expect(judge(seq, seq.out - 1)).toEqual({ kind: "false", lit: 5 });
    expect(judge(seq, seq.out + 214.4)).toEqual({ kind: "start", ms: 214 });
  });

  it("time you to the millisecond, with a word from the rules", () => {
    expect(seconds(214)).toBe("0.214");
    expect(remark(40)).toContain("a guess");
    // 400 ms for the front wing in 2026, 300 ms in 2027
    expect(remark(214, 2026)).toContain("400 ms to change position, and 300 ms from 2027.");
    expect(remark(350, 2026)).toContain("this year's front wing, which may take 400 ms");
    expect(remark(500, 2026)).toContain("The front wing was quicker: it may take 400 ms");
    expect(remark(214, 2027)).toBe("Quicker than the front wing: it may take 300 ms to change position.");
    expect(remark(350, 2027)).toContain("last year's front wing, which had 400 ms");
    expect(remark(500, 2027)).toContain("The front wing was quicker: it may take 300 ms");
  });
});

describe("the grid", () => {
  const field = (place: number) => Array.from({ length: CARS }, (_, i) => carAt(i, place));

  it("fills up while the pit lane is open", () => {
    expect(field(0).every((c) => c.shown === 0)).toBe(true);
    for (const [i, car] of field(1).entries()) {
      expect(car).toMatchObject({ x: slotX(i), speed: 0, shown: 1, blankets: 1, engine: 0 });
    }
  });

  it("follows the rules: blankets off, people gone, engines on, everyone back", () => {
    expect(field(4).every((c) => c.blankets === 0 && c.engine === 0)).toBe(true);
    expect(field(6).every((c) => c.engine === 1 && c.speed === 0)).toBe(true);
    const hands = STEPS.findIndex((s) => s.at === -15);
    for (const [, gone] of Object.values(LEAVE)) expect(gone).toBeLessThan(hands);
    expect(lampsAt(FORMATION)).toEqual({ red: 0, green: 1, blue: 0 });
    expect(lampsAt(FORMATION + 1)).toEqual({ red: 0, green: 0, blue: 1 });
    for (const [i, car] of field(LIGHTS).entries()) expect(car).toMatchObject({ x: slotX(i), speed: 0, shown: 1 });
  });

  it("has a camera for every step", () => {
    for (let place = 0; place <= LIGHTS; place += 0.25) {
      const pose = poseAt(place);
      expect(pose.distance).toBeGreaterThan(4);
      expect([...pose.target, pose.yaw, pose.pitch].every(Number.isFinite)).toBe(true);
    }
  });

  it("goes when the lights go out, with or without you", () => {
    expect(startAt(-Infinity, -1).every((c, i) => c.x === slotX(i))).toBe(true);
    const late = startAt(3, -1);
    expect(late[YOU].x).toBe(slotX(YOU));
    const behind = YOU + 2; // same side of the grid
    expect(late[behind].x).toBeGreaterThan(slotX(behind));
    // nobody drives through you
    for (let t = 0; t < 8; t += 0.02) {
      const cars = startAt(t, -1);
      for (const [i, car] of cars.entries()) {
        if (i !== YOU && Math.abs(car.x - cars[YOU].x) < 5) expect(Math.abs(car.z - cars[YOU].z)).toBeGreaterThan(1.9);
      }
    }
  });

  it("reaches 100 km/h in about two seconds", () => {
    expect(launch(0)).toEqual({ distance: 0, speed: 0 });
    expect(launch(2).speed * 3.6).toBeGreaterThan(85);
    expect(launch(2.4).speed * 3.6).toBeGreaterThan(100);
    for (let i = 0; i < CARS; i++) expect(reaction(i)).toBeGreaterThanOrEqual(0.2);
  });
});

describe("what is drawn", () => {
  it("is made of whole points", () => {
    const { points, curves } = carGeometry(5200);
    for (const [data, size] of [[points, 8], [curves, 8], [worldPoints(), 4], [crowd(), 10], [lampPoints(), 6]] as const) {
      expect(data.length % size).toBe(0);
      expect(data.every(Number.isFinite)).toBe(true);
    }
    expect(points.length / 8).toBeGreaterThan(5000);
    expect(points.length / 8).toBeLessThan(5400);
  });

  it("puts five red lights on the gantry", () => {
    const lamps = lampPoints();
    const red = new Set<number>();
    for (let i = 0; i < lamps.length; i += 6) if (lamps[i + 3] < 5) red.add(lamps[i + 3]) && expect(lamps[i]).toBeCloseTo(GANTRY - 0.6);
    expect(red.size).toBe(5);
    expect(slotZ(0)).toBe(-slotZ(1));
  });
});
