import type { Metadata } from "next";
import { Bricolage_Grotesque, IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";
import Footer from "@/components/layout/Footer";
import Navbar from "@/components/layout/Navbar";
import "./globals.css";

/* Three fonts, each with one clear job:
   - Bricolage Grotesque : headlines and the big verdict word (has character)
   - IBM Plex Sans       : all normal text
   - IBM Plex Mono       : ONLY hashes and raw metadata, where fixed-width
                           characters really help you read data
   Each font is exposed as a CSS variable (--f-...), which globals.css maps to
   Tailwind's font-display / font-sans / font-mono classes. */
const display = Bricolage_Grotesque({ variable: "--f-display", subsets: ["latin"] });
const sans = IBM_Plex_Sans({ variable: "--f-sans", subsets: ["latin"], weight: ["400", "500", "600"] });
const mono = IBM_Plex_Mono({ variable: "--f-mono", subsets: ["latin"], weight: ["400"] });

export const metadata: Metadata = {
  title: "NetraAI | Image forensics and security intelligence",
  description:
    "Upload an image to check it for edits, hidden data, and where and how it was taken.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${display.variable} ${sans.variable} ${mono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col bg-paper font-sans text-ink">
        {/* Navbar and footer are here (not in page.tsx) so every future page gets them. */}
        <Navbar />
        {children}
        <Footer />
      </body>
    </html>
  );
}
