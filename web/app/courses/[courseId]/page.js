import AskQuestion from "@/components/AskQuestion.js";
import CourseSearch from "@/components/CourseSearch.js";
import LectureList from "@/components/LectureList.js";
import ui from "@/components/ui.module.css";
import { requireCourseMemberForPage } from "@/lib/course-access.js";
import { getDatabase } from "@/lib/database.js";
import { listLecturesForCourse } from "@/lib/lectures.js";

export const metadata = { title: "Course" };

export default async function CoursePage({ params }) {
  const { courseId } = await params;
  const { membership } = await requireCourseMemberForPage(courseId, `/courses/${courseId}`);
  const lectures = await listLecturesForCourse(getDatabase(), membership.courseId);
  return (
    <main className={ui.page}>
      <p className={ui.cardMeta}>
        <span>{membership.code}</span>
        <span className={ui.badge}>{membership.role}</span>
      </p>
      <h1 className={ui.title}>{membership.title}</h1>
      <AskQuestion courseId={membership.courseId} />
      <CourseSearch courseId={membership.courseId} />
      <h2 className={ui.sectionHeading}>Lectures</h2>
      <LectureList lectures={lectures} />
    </main>
  );
}
