const COURSE_ROLES = ["student", "teacher"];
const LARGEST_DATABASE_ID = 2_147_483_647;

export const SIGN_IN_REQUIRED_MESSAGE = "Sign in to see this course.";
export const NOT_A_MEMBER_MESSAGE =
  "You are not a member of this course. Ask your teacher to add the email you signed in with.";

export function canViewCourse(membership) {
  return membership !== null && COURSE_ROLES.includes(membership.role);
}

export function canReviewQuizzes(membership) {
  return membership !== null && membership.role === "teacher";
}

export function parseCourseId(rawCourseId) {
  if (typeof rawCourseId !== "string" || !/^[1-9]\d{0,9}$/.test(rawCourseId)) {
    return null;
  }
  const courseId = Number(rawCourseId);
  return courseId <= LARGEST_DATABASE_ID ? courseId : null;
}

export function decideCourseAccess(user, membership) {
  if (!user) {
    return { allowed: false, status: 401, message: SIGN_IN_REQUIRED_MESSAGE };
  }
  if (!canViewCourse(membership)) {
    return { allowed: false, status: 403, message: NOT_A_MEMBER_MESSAGE };
  }
  return { allowed: true, status: 200, user, membership };
}

export async function checkCourseAccess(rawCourseId, { getCurrentUser, findMembership }) {
  const user = await getCurrentUser();
  if (!user) {
    return decideCourseAccess(null, null);
  }
  const courseId = parseCourseId(rawCourseId);
  const membership = courseId === null ? null : await findMembership(user.id, courseId);
  return decideCourseAccess(user, membership);
}

export function pageActionForAccess(access) {
  if (access.allowed) {
    return "show";
  }
  return access.status === 401 ? "sign_in" : "forbidden";
}

export function accessDeniedResponse(access) {
  return Response.json({ error: access.message }, { status: access.status });
}
