import Link from "next/link";
import { forbidden } from "next/navigation";
import UploadLectureForm from "@/components/UploadLectureForm.js";
import ui from "@/components/ui.module.css";
import { canManageCourse } from "@/lib/access.js";
import { requireCourseMemberForPage } from "@/lib/course-access.js";
import { getDatabase } from "@/lib/database.js";
import { nextLectureNumber } from "@/lib/lecture-uploads.js";
import { courseUploadPath, listLecturesForCourse } from "@/lib/lectures.js";

export const metadata = { title: "Upload a lecture" };

export default async function UploadLecturePage({ params }) {
  const { courseId } = await params;
  const { membership } = await requireCourseMemberForPage(courseId, courseUploadPath(courseId));
  if (!canManageCourse(membership)) {
    forbidden();
  }
  const lectures = await listLecturesForCourse(getDatabase(), membership.courseId);
  return (
    <main className={ui.page}>
      <Link href={`/courses/${membership.courseId}`} className={ui.tapLink}>
        {membership.title}
      </Link>
      <h1 className={ui.title}>Upload a lecture</h1>
      <p className={ui.muted}>
        Students can watch it right away. Search and the transcript are added once the lecture has
        been processed.
      </p>
      <UploadLectureForm
        courseId={membership.courseId}
        suggestedNumber={nextLectureNumber(lectures)}
      />
    </main>
  );
}
