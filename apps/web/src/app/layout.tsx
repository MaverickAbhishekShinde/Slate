import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SLATE — AI-Native Analytics Workspace",
  description: "Upload data, ask questions in plain language, and get verified DuckDB-backed insights.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
