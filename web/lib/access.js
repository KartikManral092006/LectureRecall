const COURSE_ROLES = ["student", "teacher"];
const LARGEST_DATABASE_ID = 2_147_483_647;

export const SIGN_IN_REQUIRED_MESSAGE = "Sign in to see this course.";
export const NOT_A_MEMBER_MESSAGE =
  "You are not a member of this course. Ask your teacher to add the email you signed in with.";
export const LECTURE_NOT_AVAILABLE_MESSAGE =
  "This lecture does not exist, or you are not a member of its course.";
export const REVIEW_NOT_AVAILABLE_MESSAGE =
  "This lecture does not exist, or you are not a teacher of its course.";

export function canViewCourse(membership) {
  return membership !== null && COURSE_ROLES.includes(membership.role);
}

export function canReviewNotesAndQuizzes(membership) {
  return membership !== null && membership.role === "teacher";
}

export function canManageCourse(membership) {
  return membership !== null && membership.role === "teacher";
}

export function isSiteAdmin(user, adminEmails) {
  return user !== null && adminEmails.includes(user.email.toLowerCase());
}

export function parseDatabaseId(rawId) {
  if (typeof rawId !== "string" || !/^[1-9]\d{0,9}$/.test(rawId)) {
    return null;
  }
  const id = Number(rawId);
  return id <= LARGEST_DATABASE_ID ? id : null;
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
  const courseId = parseDatabaseId(rawCourseId);
  const membership = courseId === null ? null : await findMembership(user.id, courseId);
  return decideCourseAccess(user, membership);
}

export function decideLectureAccess(user, lectureWithMembership) {
  if (!user) {
    return { allowed: false, status: 401, message: SIGN_IN_REQUIRED_MESSAGE };
  }
  if (lectureWithMembership === null || !canViewCourse(lectureWithMembership.membership)) {
    return { allowed: false, status: 403, message: LECTURE_NOT_AVAILABLE_MESSAGE };
  }
  const { lecture, membership } = lectureWithMembership;
  return { allowed: true, status: 200, user, lecture, membership };
}

export async function checkLectureAccess(rawLectureId, { getCurrentUser, findLectureForMember }) {
  const user = await getCurrentUser();
  if (!user) {
    return decideLectureAccess(null, null);
  }
  const lectureId = parseDatabaseId(rawLectureId);
  const lectureWithMembership =
    lectureId === null ? null : await findLectureForMember(user.id, lectureId);
  return decideLectureAccess(user, lectureWithMembership);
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
