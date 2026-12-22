import Link from "next/link";

export default function NotFound() {
  return (
    <div className="empty-page">
      <h1>Not in the regulations</h1>
      <p>
        That article doesn&apos;t exist in the indexed 2026 regulations.{" "}
        <Link href="/regulations">Browse the contents</Link> or search instead.
      </p>
    </div>
  );
}
