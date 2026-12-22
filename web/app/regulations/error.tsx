"use client";

export default function RegulationsError({ reset }: { error: Error; reset: () => void }) {
  return (
    <div className="error" role="alert">
      <p>The regulations couldn&apos;t be loaded. The server may be waking up.</p>
      <button type="button" onClick={reset}>
        Try again
      </button>
    </div>
  );
}
