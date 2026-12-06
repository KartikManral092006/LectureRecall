import Link from "next/link";
import ui from "@/components/ui.module.css";
import { REVIEW_NOT_AVAILABLE_MESSAGE } from "@/lib/access.js";

export default function ReviewForbidden() {
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>No access</h1>
      <p className={ui.muted}>{REVIEW_NOT_AVAILABLE_MESSAGE}</p>
      <Link href="/courses" className={ui.button}>
        Back to my courses
      </Link>
    </main>
  );
}
