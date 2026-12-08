import Link from "next/link";
import manage from "@/components/Manage.module.css";
import ui from "@/components/ui.module.css";
import { isSiteAdmin } from "@/lib/access.js";
import { requireSignedInUserForPage } from "@/lib/course-access.js";
import { listCoursesForUser } from "@/lib/courses.js";
import { getDatabase } from "@/lib/database.js";
import { readAdminEmails } from "@/lib/settings.js";

export const metadata = { title: "My courses" };

export default async function MyCoursesPage() {
  const user = await requireSignedInUserForPage("/courses");
  const courses = await listCoursesForUser(getDatabase(), user.id);
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>My courses</h1>
      {isSiteAdmin(user, readAdminEmails()) && (
        <p className={manage.links}>
          <Link href="/courses/new" className={ui.secondaryButton}>
            Create a course
          </Link>
        </p>
      )}
      {courses.length === 0 ? (
        <p className={ui.muted}>
          You are not in any course yet. Ask your teacher to add {user.email}.
        </p>
      ) : (
        <ul className={ui.cardList}>
          {courses.map((course) => (
            <li key={course.courseId}>
              <Link href={`/courses/${course.courseId}`} className={ui.card}>
                <h2 className={ui.cardTitle}>{course.title}</h2>
                <p className={ui.cardMeta}>
                  <span>{course.code}</span>
                  <span className={ui.badge}>{course.role}</span>
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
