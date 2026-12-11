import type { Metadata, Viewport } from "next";
import { Roboto, Roboto_Mono } from "next/font/google";
import "./globals.css";

// v3 type: Roboto for words, Roboto Mono for every figure (money, counts, IDs).
// Both are variable fonts: one file each covers every weight the app uses.
const roboto = Roboto({
  variable: "--font-roboto",
  subsets: ["latin"],
  display: "swap",
});

const robotoMono = Roboto_Mono({
  variable: "--font-roboto-mono",
  subsets: ["latin"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "NetGainZ",
  description: "Know what your business kept, not just what it took.",
  applicationName: "NetGainZ",
  // iPhone: launched from the home screen it runs in its own window. The status
  // bar stays a solid black strip above the app rather than lying over the header.
  appleWebApp: { capable: true, title: "NetGainZ", statusBarStyle: "black" },
  // Stop iOS turning amounts and member codes into "call this number" links.
  formatDetection: { telephone: false },
};

// Phones and tablets: render at the device's real width, let the owner
// pinch-zoom if they want to, and paint the app colour behind the notch.
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#0B100E",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${roboto.variable} ${robotoMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
