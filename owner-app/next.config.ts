import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async headers() {
    return [
      // The service worker must never be served from a cache (a phone would keep
      // running an old one), and may only ever load code from this site.
      {
        source: "/sw.js",
        headers: [
          { key: "Content-Type", value: "application/javascript; charset=utf-8" },
          { key: "Cache-Control", value: "no-cache, no-store, must-revalidate" },
          { key: "Content-Security-Policy", value: "default-src 'self'; script-src 'self'" },
        ],
      },
      // Hardening for the real site. Left off in development, where the app is
      // previewed inside frames to check phone layouts.
      ...(process.env.NODE_ENV === "production"
        ? [
            {
              source: "/(.*)",
              headers: [
                { key: "X-Content-Type-Options", value: "nosniff" },
                { key: "X-Frame-Options", value: "DENY" },
                { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
              ],
            },
          ]
        : []),
    ];
  },
};

export default nextConfig;
