import { redirect } from "next/navigation";
import GoogleSignInButton from "@/components/GoogleSignInButton.js";
import ui from "@/components/ui.module.css";
import { getCurrentUser } from "@/lib/current-user.js";
import { safeReturnPath } from "@/lib/navigation.js";

export const metadata = { title: "Sign in · LectureRecall" };

export default async function SignInPage({ searchParams }) {
  const { next, error } = await searchParams;
  const returnPath = safeReturnPath(next);
  const user = await getCurrentUser();
  if (user) {
    redirect(returnPath);
  }
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>Sign in</h1>
      <p className={ui.muted}>
        Use the Google account your teacher added to the course. Anyone can sign in, but you only
        see courses you are a member of.
      </p>
      {error && (
        <p role="alert" className={ui.error}>
          Google sign-in did not finish. Please try again.
        </p>
      )}
      <GoogleSignInButton returnPath={returnPath} />
    </main>
  );
}
