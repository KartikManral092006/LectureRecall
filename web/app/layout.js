import SiteFooter from "@/components/SiteFooter.js";
import SiteHeader from "@/components/SiteHeader.js";
import "./globals.css";

export const metadata = {
  title: { template: "%s - LectureRecall", default: "LectureRecall" },
  description: "Search your course lectures and jump to the moment an idea was explained.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <SiteHeader />
        {children}
        <SiteFooter />
      </body>
    </html>
  );
}
