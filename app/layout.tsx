import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Poems — Interactive Literary Experiences",
  description:
    "An interactive poetry collection featuring Robert Frost's Stopping by Woods on a Snowy Evening with stanza-by-stanza visual progression, study notes, and Ask the Poem.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-[#0b1118] text-[#eef2f6] selection:bg-[#9fb4c7]/30 selection:text-white">
        {children}
      </body>
    </html>
  );
}
