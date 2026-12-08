import Link from "next/link";
import { forbidden } from "next/navigation";
import AddMemberForm from "@/components/AddMemberForm.js";
import MemberList from "@/components/MemberList.js";
import ui from "@/components/ui.module.css";
import { canManageCourse } from "@/lib/access.js";
import { requireCourseMemberForPage } from "@/lib/course-access.js";
import { listCourseMembers } from "@/lib/courses.js";
import { getDatabase } from "@/lib/database.js";
import { courseMembersPath } from "@/lib/lectures.js";

export const metadata = { title: "People" };

export default async function CoursePeoplePage({ params }) {
  const { courseId } = await params;
  const { user, membership } = await requireCourseMemberForPage(
    courseId,
    courseMembersPath(courseId),
  );
  if (!canManageCourse(membership)) {
    forbidden();
  }
  const members = await listCourseMembers(getDatabase(), membership.courseId);
  return (
    <main className={ui.page}>
      <Link href={`/courses/${membership.courseId}`} className={ui.tapLink}>
        {membership.title}
      </Link>
      <h1 className={ui.title}>People</h1>
      <p className={ui.muted}>
        Students see the course&apos;s lectures, search and quizzes. Teachers can also upload
        lectures, review notes and quizzes, and manage this list.
      </p>
      <AddMemberForm courseId={membership.courseId} />
      <h2 className={ui.sectionHeading}>In this course ({members.length})</h2>
      <MemberList courseId={membership.courseId} members={members} currentUserId={user.id} />
    </main>
  );
}
