import Link from "next/link";
import ui from "@/components/ui.module.css";
import { getCurrentUser } from "@/lib/current-user.js";

export default async function HomePage() {
  const user = await getCurrentUser();
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>LectureRecall</h1>
      <p className={ui.muted}>
        Search your course lectures and jump to the moment an idea was explained.
      </p>
      {user ? (
        <Link href="/courses" className={ui.button}>
          Go to my courses
        </Link>
      ) : (
        <Link href="/sign-in" className={ui.button}>
          Sign in with Google
        </Link>
      )}
    </main>
  );
}
