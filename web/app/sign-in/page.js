import { redirect } from "next/navigation";
import GoogleSignInButton from "@/components/GoogleSignInButton.js";
import ui from "@/components/ui.module.css";
import { getCurrentUser } from "@/lib/current-user.js";
import { safeReturnPath } from "@/lib/navigation.js";
import styles from "./page.module.css";

export const metadata = { title: "Sign in" };

export default async function SignInPage({ searchParams }) {
  const { next, error } = await searchParams;
  const returnPath = safeReturnPath(next);
  const user = await getCurrentUser();
  if (user) {
    redirect(returnPath);
  }
  return (
    <main className={styles.page}>
      <div className={styles.card}>
        <h1 className={styles.title}>Sign in</h1>
        <p className={styles.text}>
          Use the Google account your teacher added to the course. Anyone can sign in, but you only
          see courses you are a member of.
        </p>
        {error && (
          <p role="alert" className={ui.error}>
            Google sign-in did not finish. Please try again.
          </p>
        )}
        <GoogleSignInButton returnPath={returnPath} />
      </div>
    </main>
  );
}
