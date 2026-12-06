import Link from "next/link";
import styles from "./SiteFooter.module.css";
import ui from "./ui.module.css";

export default function SiteFooter() {
  return (
    <footer className={styles.footer}>
      <nav className={styles.nav} aria-label="Footer">
        <Link href="/privacy" className={ui.tapLink}>
          Privacy: what LectureRecall stores
        </Link>
      </nav>
    </footer>
  );
}
