import { respondToAddMember } from "@/lib/course-management.js";
import { memberManagementDependencies } from "@/lib/management-dependencies.js";

export async function POST(request, { params }) {
  const { courseId } = await params;
  return respondToAddMember({
    rawCourseId: courseId,
    request,
    ...memberManagementDependencies(),
  });
}
