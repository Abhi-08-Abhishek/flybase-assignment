import type { Metadata } from "next";
import "./globals.css";
import { FeedbackProvider } from "@/components/ui/FeedbackProvider";

export const metadata: Metadata = {
  title: "FlytBase Drone Security Analyst",
  description: "Agentic AI prototype for autonomous drone patrol vision, telemetry reasoning, hybrid frame indexing, and grounded Q&A.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-theme="white">
      <body className="antialiased">
        <FeedbackProvider>{children}</FeedbackProvider>
      </body>
    </html>
  );
}
