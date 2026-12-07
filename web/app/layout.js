import { Anek_Devanagari, Eczar } from "next/font/google";
import SiteFooter from "@/components/SiteFooter.js";
import SiteHeader from "@/components/SiteHeader.js";
import "lenis/dist/lenis.css";
import "./globals.css";

const bodyFont = Anek_Devanagari({ subsets: ["latin"], variable: "--font-anek" });
const displayFont = Eczar({ subsets: ["latin"], variable: "--font-eczar" });

export const metadata = {
  title: { template: "%s - LectureRecall", default: "LectureRecall" },
  description: "Search your course lectures and jump to the moment an idea was explained.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" className={`${bodyFont.variable} ${displayFont.variable}`}>
      <body>
        <SiteHeader />
        {children}
        <SiteFooter />
      </body>
    </html>
  );
}
