import {
  accessDeniedResponse,
  canManageCourse,
  checkCourseAccess,
  isSiteAdmin,
  parseDatabaseId,
  SIGN_IN_REQUIRED_MESSAGE,
} from "./access.js";
import {
  normalizeCourseCode,
  normalizeCourseTitle,
  normalizeEmail,
  normalizeRole,
} from "./courses.js";
import { readJsonBody } from "./json-body.js";

const UNIQUE_VIOLATION = "23505";
const NO_STORE = { "cache-control": "private, no-store" };

export const NOT_AN_ADMIN_MESSAGE = "Only a site admin can create courses.";
export const NOT_A_COURSE_TEACHER_MESSAGE = "Only a teacher of this course can manage it.";
export const OWN_MEMBERSHIP_MESSAGE =
  "You cannot change or remove your own membership. Ask another teacher of the course.";
export const NOT_A_MEMBER_TO_REMOVE_MESSAGE = "That person is not a member of this course.";

function errorResponse(message, status) {
  return Response.json({ error: message }, { status, headers: NO_STORE });
}

export function readCourseForm(body) {
  try {
    return {
      ok: true,
      course: {
        code: normalizeCourseCode(body?.code),
        title: normalizeCourseTitle(body?.title),
        teacherEmail: normalizeEmail(body?.teacherEmail),
      },
    };
  } catch (error) {
    return { ok: false, message: error.message };
  }
}

export function readMemberForm(body) {
  try {
    return {
      ok: true,
      member: { email: normalizeEmail(body?.email), role: normalizeRole(body?.role) },
    };
  } catch (error) {
    return { ok: false, message: error.message };
  }
}

export async function respondToCreateCourse({
  request,
  getCurrentUser,
  adminEmails,
  createCourse,
}) {
  const user = await getCurrentUser();
  if (!user) {
    return errorResponse(SIGN_IN_REQUIRED_MESSAGE, 401);
  }
  if (!isSiteAdmin(user, adminEmails)) {
    return errorResponse(NOT_AN_ADMIN_MESSAGE, 403);
  }
  const form = readCourseForm(await readJsonBody(request));
  if (!form.ok) {
    return errorResponse(form.message, 400);
  }
  try {
    const course = await createCourse(form.course);
    return Response.json({ courseId: course.id }, { status: 201, headers: NO_STORE });
  } catch (error) {
    if (error.code === UNIQUE_VIOLATION) {
      return errorResponse(`A course with code ${form.course.code} already exists.`, 409);
    }
    throw error;
  }
}

async function checkTeacherOfCourse(rawCourseId, { getCurrentUser, findMembership }) {
  const access = await checkCourseAccess(rawCourseId, { getCurrentUser, findMembership });
  if (!access.allowed) {
    return { allowed: false, response: accessDeniedResponse(access) };
  }
  if (!canManageCourse(access.membership)) {
    return { allowed: false, response: errorResponse(NOT_A_COURSE_TEACHER_MESSAGE, 403) };
  }
  return { allowed: true, user: access.user, courseId: access.membership.courseId };
}

export async function respondToAddMember({
  rawCourseId,
  request,
  getCurrentUser,
  findMembership,
  addMember,
}) {
  const teacher = await checkTeacherOfCourse(rawCourseId, { getCurrentUser, findMembership });
  if (!teacher.allowed) {
    return teacher.response;
  }
  const form = readMemberForm(await readJsonBody(request));
  if (!form.ok) {
    return errorResponse(form.message, 400);
  }
  if (form.member.email === teacher.user.email.toLowerCase()) {
    return errorResponse(OWN_MEMBERSHIP_MESSAGE, 409);
  }
  const added = await addMember(teacher.courseId, form.member);
  return Response.json(
    { email: added.email, role: added.role, userCreated: added.userCreated },
    { status: 201, headers: NO_STORE },
  );
}

export async function respondToRemoveMember({
  rawCourseId,
  rawUserId,
  getCurrentUser,
  findMembership,
  removeMember,
}) {
  const teacher = await checkTeacherOfCourse(rawCourseId, { getCurrentUser, findMembership });
  if (!teacher.allowed) {
    return teacher.response;
  }
  const userId = parseDatabaseId(rawUserId);
  if (userId === teacher.user.id) {
    return errorResponse(OWN_MEMBERSHIP_MESSAGE, 409);
  }
  const removed = userId !== null && (await removeMember(teacher.courseId, userId));
  if (!removed) {
    return errorResponse(NOT_A_MEMBER_TO_REMOVE_MESSAGE, 404);
  }
  return new Response(null, { status: 204, headers: NO_STORE });
}
