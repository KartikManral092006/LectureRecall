import { forbidden, redirect } from "next/navigation";
import { checkCourseAccess, pageActionForAccess } from "./access.js";
import { findMembership } from "./courses.js";
import { getCurrentUser } from "./current-user.js";
import { getDatabase } from "./database.js";
import { signInPath } from "./navigation.js";

function courseAccessDependencies() {
  return {
    getCurrentUser,
    findMembership: (userId, courseId) => findMembership(getDatabase(), userId, courseId),
  };
}

export async function requireCourseMemberForPage(rawCourseId, returnPath) {
  const access = await checkCourseAccess(rawCourseId, courseAccessDependencies());
  const action = pageActionForAccess(access);
  if (action === "sign_in") {
    redirect(signInPath(returnPath));
  }
  if (action === "forbidden") {
    forbidden();
  }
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
