import Link from "next/link";
import ui from "@/components/ui.module.css";
import { NOT_A_TEACHER_MESSAGE } from "@/lib/generation.js";

export default function ReviewForbidden() {
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>No access</h1>
      <p className={ui.muted}>{NOT_A_TEACHER_MESSAGE}</p>
      <Link href="/courses" className={ui.button}>
        Back to my courses
      </Link>
    </main>
  );
}
