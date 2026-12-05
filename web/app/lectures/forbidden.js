import Link from "next/link";
import ui from "@/components/ui.module.css";
import { LECTURE_NOT_AVAILABLE_MESSAGE } from "@/lib/access.js";

export default function LectureForbidden() {
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>No access</h1>
      <p className={ui.muted}>{LECTURE_NOT_AVAILABLE_MESSAGE}</p>
      <Link href="/courses" className={ui.button}>
        Back to my courses
      </Link>
    </main>
  );
}
