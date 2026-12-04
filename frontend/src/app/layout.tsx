import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { MotionProvider } from "@/components/motion-provider";
import { ToastProvider } from "@/components/toaster";
import "./globals.css";

// Polices auto-hébergées (licence OFL, voir src/fonts/LICENSE-*) : aucun appel à Google au build
// ni chez l'utilisateur, sous-ensemble latin uniquement (léger sur connexion lente).
const heading = localFont({
  src: [
    { path: "../fonts/schibsted-grotesk-latin-600-normal.woff2", weight: "600", style: "normal" },
    { path: "../fonts/schibsted-grotesk-latin-700-normal.woff2", weight: "700", style: "normal" },
    { path: "../fonts/schibsted-grotesk-latin-800-normal.woff2", weight: "800", style: "normal" },
  ],
  variable: "--font-heading",
  display: "swap",
  fallback: ["system-ui", "Segoe UI", "Arial", "sans-serif"],
});

const body = localFont({
  src: [
    { path: "../fonts/atkinson-hyperlegible-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "../fonts/atkinson-hyperlegible-latin-700-normal.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-body",
  display: "swap",
  fallback: ["system-ui", "Segoe UI", "Arial", "sans-serif"],
});

export const metadata: Metadata = {
  title: { default: "QRYA Study Studio", template: "%s | QRYA Study Studio" },
  description: "Importez vos cours, générez quiz, cartes de révision et résumés, puis suivez votre progression.",
};

export const viewport: Viewport = {
  themeColor: "#0b1d3a",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr" className={`${heading.variable} ${body.variable}`}>
      <body className="min-h-dvh antialiased">
        <MotionProvider>
          <ToastProvider>{children}</ToastProvider>
        </MotionProvider>
      </body>
    </html>
  );
}
