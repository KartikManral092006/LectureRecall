import Link from "next/link";
import { getCurrentUser } from "@/lib/current-user.js";
import SignOutButton from "./SignOutButton.js";
import styles from "./SiteHeader.module.css";
import ui from "./ui.module.css";

export default async function SiteHeader() {
  const user = await getCurrentUser();
  return (
    <header className={styles.header}>
      <nav className={styles.nav} aria-label="Main">
        <Link href="/" className={styles.brand}>
          <span className={styles.brandMark} aria-hidden="true">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
              <rect x="3" y="9" width="2.4" height="6" rx="1.2" />
              <rect x="7.4" y="6" width="2.4" height="12" rx="1.2" />
              <rect x="11.8" y="3" width="2.4" height="18" rx="1.2" />
              <rect x="16.2" y="7" width="2.4" height="10" rx="1.2" />
            </svg>
          </span>
          LectureRecall
        </Link>
        <div className={styles.links}>
          <Link href="/courses" className={styles.link}>
            My courses
          </Link>
          {user ? (
            <>
              <span className={styles.userName}>{user.name}</span>
              <SignOutButton />
            </>
          ) : (
            <Link href="/sign-in" className={ui.button}>
              Sign in
            </Link>
          )}
        </div>
      </nav>
    </header>
  );
}
