"use client";

export default function SharedError({ reset }: { error: Error; reset: () => void }) {
  return (
    <main id="content" className="page-main">
      <div className="error" role="alert">
        <p>The answer couldn&apos;t be opened. The server may be waking up.</p>
        <button type="button" onClick={reset}>
          Try again
        </button>
      </div>
    </main>
  );
}
