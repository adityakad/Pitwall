/** Five red lights: they come on one by one while an answer is prepared, then all go out. */
export function StartLights({ lit, out = false }: { lit: number; out?: boolean }) {
  return (
    <span className={out ? "lights out" : "lights"} aria-hidden="true">
      {[1, 2, 3, 4, 5].map((n) => (
        <span key={n} className={n <= lit ? "on" : ""} />
      ))}
    </span>
  );
}
