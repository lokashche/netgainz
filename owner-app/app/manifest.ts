import type { MetadataRoute } from "next";

/**
 * What makes the owner app installable: "Add to Home Screen" on a phone gives
 * it an icon, its own window with no browser bars, and the app's colour behind
 * the status bar. No app store is involved; the app updates itself like the
 * website it is.
 *
 * It opens on Home, whatever page it was installed from.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "NetGainZ",
    short_name: "NetGainZ",
    description: "Know what your business kept, not just what it took.",
    start_url: "/dashboard",
    scope: "/",
    display: "standalone",
    background_color: "#0B100E",
    theme_color: "#0B100E",
    categories: ["business", "finance", "productivity"],
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      // The same art: its letters sit inside the safe circle, so Android may
      // crop it to whatever shape the phone uses.
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
