import type { NextConfig } from "next";

// The PitWall API. Public, not a secret: it is built into the page and called from the browser.
// Builds on Vercel default to the deployed API, so the project needs no settings; set
// NEXT_PUBLIC_API_URL to point a build elsewhere. Elsewhere the default is a local `make run`.
const DEPLOYED_API = "https://pitwall-r64n.onrender.com";
const apiUrl =
  process.env.NEXT_PUBLIC_API_URL || (process.env.VERCEL ? DEPLOYED_API : "http://localhost:8000");

const config: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  env: { NEXT_PUBLIC_API_URL: apiUrl },
  // The end-to-end tests build against a mock API into their own folder, so they never mix
  // with a normal build (NEXT_PUBLIC_* values are baked into the bundle at build time).
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
      // shared answers are for the people they were sent to, not for search engines
      { source: "/answer/:token", headers: [{ key: "X-Robots-Tag", value: "noindex" }] },
      { source: "/was-that-legal/:token([^/]*\\.[^/]*)", headers: [{ key: "X-Robots-Tag", value: "noindex" }] },
    ];
  },
};

export default config;
