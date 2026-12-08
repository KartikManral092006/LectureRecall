import { respondToRemoveMember } from "@/lib/course-management.js";
import { memberManagementDependencies } from "@/lib/management-dependencies.js";

export async function DELETE(request, { params }) {
  const { courseId, userId } = await params;
  return respondToRemoveMember({
    rawCourseId: courseId,
    rawUserId: userId,
    ...memberManagementDependencies(),
  });
}
