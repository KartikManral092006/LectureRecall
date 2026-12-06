import { forbidden, redirect } from "next/navigation";
import { checkCourseAccess, checkLectureAccess, pageActionForAccess } from "./access.js";
import { findMembership } from "./courses.js";
import { getCurrentUser } from "./current-user.js";
import { getDatabase } from "./database.js";
import { findLectureForMember } from "./lectures.js";
import { signInPath } from "./navigation.js";

export function courseAccessDependencies() {
  return {
    getCurrentUser,
    findMembership: (userId, courseId) => findMembership(getDatabase(), userId, courseId),
  };
}

export function lectureAccessDependencies() {
  return {
    getCurrentUser,
    findLectureForMember: (userId, lectureId) =>
      findLectureForMember(getDatabase(), userId, lectureId),
  };
}

function stopUnlessAllowed(access, returnPath) {
  const action = pageActionForAccess(access);
  if (action === "sign_in") {
    redirect(signInPath(returnPath));
  }
  if (action === "forbidden") {
    forbidden();
  }
}

export async function requireCourseMemberForPage(rawCourseId, returnPath) {
  const access = await checkCourseAccess(rawCourseId, courseAccessDependencies());
  stopUnlessAllowed(access, returnPath);
  return access;
}

export async function requireLectureMemberForPage(rawLectureId, returnPath) {
  const access = await checkLectureAccess(rawLectureId, lectureAccessDependencies());
  stopUnlessAllowed(access, returnPath);
  return access;
}

export async function checkCourseAccessForRoute(rawCourseId) {
  return checkCourseAccess(rawCourseId, courseAccessDependencies());
}

export async function requireSignedInUserForPage(returnPath) {
  const user = await getCurrentUser();
  if (!user) {
    redirect(signInPath(returnPath));
  }
  return user;
}
