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
