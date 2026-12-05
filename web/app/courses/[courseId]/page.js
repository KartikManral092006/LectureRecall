import ui from "@/components/ui.module.css";
import { requireCourseMemberForPage } from "@/lib/course-access.js";

export default async function CoursePage({ params }) {
  const { courseId } = await params;
  const { membership } = await requireCourseMemberForPage(courseId, `/courses/${courseId}`);
  return (
    <main className={ui.page}>
      <p className={ui.muted}>
        {membership.code} · <span className={ui.badge}>{membership.role}</span>
      </p>
      <h1 className={ui.title}>{membership.title}</h1>
      <p className={ui.muted}>Lectures will appear here once they are imported.</p>
    </main>
  );
}
