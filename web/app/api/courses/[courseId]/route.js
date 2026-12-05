import { accessDeniedResponse } from "@/lib/access.js";
import { checkCourseAccessForRoute } from "@/lib/course-access.js";

export async function GET(request, { params }) {
  const { courseId } = await params;
  const access = await checkCourseAccessForRoute(courseId);
  if (!access.allowed) {
    return accessDeniedResponse(access);
  }
  const { membership } = access;
  return Response.json({
    id: membership.courseId,
    code: membership.code,
    title: membership.title,
    role: membership.role,
  });
}
