import type { Metadata, Viewport } from "next";
import { IBM_Plex_Mono, Inter } from "next/font/google";

import { AppShell } from "@/components/layout/app-shell";
import { SystemStatusProvider } from "@/components/providers/system-status";
import { cx } from "@/lib/cx";

import "./globals.css";

// Inter for text and figures; IBM Plex Mono for tickers, identifiers and code.
const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const plexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-mono",
});

export const metadata: Metadata = {
  title: { default: "Valuation Terminal", template: "%s · Valuation Terminal" },
  description: "A company research and valuation workspace built on SEC EDGAR data.",
  applicationName: "Valuation Terminal",
};

export const viewport: Viewport = {
  themeColor: "#0b0e13",
  colorScheme: "dark",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={cx(inter.variable, plexMono.variable, "antialiased")}>
      <body className="bg-canvas font-sans text-ink">
        <SystemStatusProvider>
          <AppShell>{children}</AppShell>
        </SystemStatusProvider>
      </body>
    </html>
  );
}
