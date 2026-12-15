import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { FeedbackProvider } from "@/components/ui/FeedbackProvider";

// Served from this site, so the page never waits for a font server.
const geist = localFont({ src: "../assets/geist.woff2", weight: "100 900", variable: "--font-geist", display: "swap" });

export const metadata: Metadata = {
  title: "Drone Security Analyst",
  description: "Watches drone patrol video, writes a log, raises alerts and answers questions about what was seen.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={geist.variable}>
      <body>
        <FeedbackProvider>{children}</FeedbackProvider>
      </body>
    </html>
  );
}
