import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "PitWall · Cited answers from the 2026 F1 regulations",
  icons: { icon: "/favicon.svg" },
  description:
    "Ask about the 2026 FIA Formula 1 Sporting and Technical Regulations and get an answer " +
    "that cites the exact article, with the quoted text.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f6f6f4" },
    { media: "(prefers-color-scheme: dark)", color: "#121316" },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
