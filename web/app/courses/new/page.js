import { forbidden } from "next/navigation";
import CreateCourseForm from "@/components/CreateCourseForm.js";
import ui from "@/components/ui.module.css";
import { isSiteAdmin } from "@/lib/access.js";
import { requireSignedInUserForPage } from "@/lib/course-access.js";
import { readAdminEmails } from "@/lib/settings.js";

export const metadata = { title: "Create a course" };

export default async function NewCoursePage() {
  const user = await requireSignedInUserForPage("/courses/new");
  if (!isSiteAdmin(user, readAdminEmails())) {
    forbidden();
  }
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>Create a course</h1>
      <p className={ui.muted}>
        Only lectures whose lecturer agreed may be added to a course. You can add yourself as the
        teacher and invite others later.
      </p>
      <CreateCourseForm adminEmail={user.email} />
    </main>
  );
}
