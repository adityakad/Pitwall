import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { Flight } from "@/components/Flight";
import { WakeServer } from "@/components/WakeServer";
import { SITE } from "@/lib/site";
import "./globals.css";

// Archivo (SIL Open Font License, see app/fonts/OFL.txt), served from here: its width axis does
// the work of a second typeface, wide for headlines and narrow for article numbers.
const archivo = localFont({
  src: "./fonts/archivo-latin.woff2",
  variable: "--font",
  weight: "100 900",
  declarations: [{ prop: "font-stretch", value: "62% 125%" }],
});

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  // One address per page, whatever the query: a quote, a filter and a question to send don't make
  // another page. Pages that need a different one say so themselves.
  alternates: { canonical: "./" },
  title: "PitWall · Cited answers from the F1 regulations",
  icons: { icon: "/favicon.svg" },
  description:
    "Ask about the FIA Formula 1 Regulations for 2026 and 2027, all six sections, and get an answer " +
    "that cites the exact article, with the quoted text.",
  openGraph: { type: "website", siteName: "PitWall" },
  twitter: { card: "summary_large_image" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#eef0ee" },
    { media: "(prefers-color-scheme: dark)", color: "#0b0d10" },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={archivo.variable}>
      <body>
        <a href="#content" className="skip">
          Skip to content
        </a>
        {children}
        <Flight />
        <WakeServer />
      </body>
    </html>
  );
}
