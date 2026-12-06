import assert from "node:assert/strict";
import { test } from "node:test";
import {
  LECTURE_NOT_AVAILABLE_MESSAGE,
  NOT_A_MEMBER_MESSAGE,
  SIGN_IN_REQUIRED_MESSAGE,
  accessDeniedResponse,
  canReviewNotesAndQuizzes,
  canViewCourse,
  checkCourseAccess,
  checkLectureAccess,
  decideCourseAccess,
  decideLectureAccess,
  pageActionForAccess,
  parseDatabaseId,
} from "../lib/access.js";

const student = { courseId: 7, code: "CS-OS", title: "Operating Systems", role: "student" };
const teacher = { ...student, role: "teacher" };
const signedInUser = { id: 3, name: "Asha", email: "asha@example.com" };

function fakeDependencies({ user, memberships = {} }) {
  const membershipLookups = [];
  return {
    membershipLookups,
    getCurrentUser: async () => user,
    findMembership: async (userId, courseId) => {
      membershipLookups.push({ userId, courseId });
      return memberships[`${userId}:${courseId}`] ?? null;
    },
  };
}

test("canViewCourse allows the member when their role is student or teacher", () => {
  assert.equal(canViewCourse(student), true);
  assert.equal(canViewCourse(teacher), true);
});

test("canViewCourse refuses when there is no membership", () => {
  assert.equal(canViewCourse(null), false);
});

test("canViewCourse refuses the member when their role is unknown", () => {
  assert.equal(canViewCourse({ ...student, role: "visitor" }), false);
});

test("canReviewNotesAndQuizzes allows the member only when their role is teacher", () => {
  assert.equal(canReviewNotesAndQuizzes(teacher), true);
  assert.equal(canReviewNotesAndQuizzes(student), false);
  assert.equal(canReviewNotesAndQuizzes(null), false);
});

test("parseDatabaseId accepts the value when it is a positive whole number", () => {
  assert.equal(parseDatabaseId("1"), 1);
  assert.equal(parseDatabaseId("2147483647"), 2147483647);
});

test("parseDatabaseId rejects the value when it is not a database id", () => {
  for (const rawId of ["0", "-1", "01", "1.5", "abc", "1;DROP", "", "2147483648", null]) {
    assert.equal(parseDatabaseId(rawId), null, `expected ${rawId} to be rejected`);
  }
});

test("decideCourseAccess asks the visitor to sign in when they are signed out", () => {
  assert.deepEqual(decideCourseAccess(null, null), {
    allowed: false,
    status: 401,
    message: SIGN_IN_REQUIRED_MESSAGE,
  });
});

test("decideCourseAccess forbids the user when they are signed in but not a member", () => {
  assert.deepEqual(decideCourseAccess(signedInUser, null), {
    allowed: false,
    status: 403,
    message: NOT_A_MEMBER_MESSAGE,
  });
});

test("decideCourseAccess returns the membership when the user is a member", () => {
  const access = decideCourseAccess(signedInUser, student);

  assert.equal(access.allowed, true);
  assert.equal(access.membership, student);
  assert.equal(access.user, signedInUser);
});

test("checkCourseAccess returns 401 without looking up memberships when signed out", async () => {
  const dependencies = fakeDependencies({ user: null });

  const access = await checkCourseAccess("7", dependencies);

  assert.equal(access.status, 401);
  assert.deepEqual(dependencies.membershipLookups, []);
});

test("checkCourseAccess returns 403 when the user does not belong to the course", async () => {
  const dependencies = fakeDependencies({ user: signedInUser, memberships: { "3:7": student } });

  const access = await checkCourseAccess("8", dependencies);

  assert.equal(access.status, 403);
  assert.deepEqual(dependencies.membershipLookups, [{ userId: 3, courseId: 8 }]);
});

test("checkCourseAccess allows the user when they are a member of the course", async () => {
  const dependencies = fakeDependencies({ user: signedInUser, memberships: { "3:7": teacher } });

  const access = await checkCourseAccess("7", dependencies);

  assert.equal(access.allowed, true);
  assert.equal(access.membership.role, "teacher");
});

test("checkCourseAccess returns 403 without querying when the id is malformed", async () => {
  const dependencies = fakeDependencies({ user: signedInUser });

  const access = await checkCourseAccess("7 OR 1=1", dependencies);

  assert.equal(access.status, 403);
  assert.deepEqual(dependencies.membershipLookups, []);
});

test("pageActionForAccess shows, redirects to sign-in or forbids when given each access decision", () => {
  assert.equal(pageActionForAccess(decideCourseAccess(signedInUser, student)), "show");
  assert.equal(pageActionForAccess(decideCourseAccess(null, null)), "sign_in");
  assert.equal(pageActionForAccess(decideCourseAccess(signedInUser, null)), "forbidden");
});

test("accessDeniedResponse carries the status and a clear message when access is denied", async () => {
  const response = accessDeniedResponse(decideCourseAccess(signedInUser, null));

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_A_MEMBER_MESSAGE });
});

const scheduling = { id: 12, courseId: 7, number: 3, title: "Scheduling" };

function fakeLectureDependencies({ user, lecturesByMember = {} }) {
  const lectureLookups = [];
  return {
    lectureLookups,
    getCurrentUser: async () => user,
    findLectureForMember: async (userId, lectureId) => {
      lectureLookups.push({ userId, lectureId });
      return lecturesByMember[`${userId}:${lectureId}`] ?? null;
    },
  };
}

test("decideLectureAccess asks the visitor to sign in when they are signed out", () => {
  assert.deepEqual(decideLectureAccess(null, null), {
    allowed: false,
    status: 401,
    message: SIGN_IN_REQUIRED_MESSAGE,
  });
});

test("decideLectureAccess forbids when the lecture was not found for this user", () => {
  assert.deepEqual(decideLectureAccess(signedInUser, null), {
    allowed: false,
    status: 403,
    message: LECTURE_NOT_AVAILABLE_MESSAGE,
  });
});

test("decideLectureAccess forbids when the membership role is unknown", () => {
  const visitor = { lecture: scheduling, membership: { ...student, role: "visitor" } };

  assert.equal(decideLectureAccess(signedInUser, visitor).status, 403);
});

test("checkLectureAccess returns 401 without looking up the lecture when signed out", async () => {
  const dependencies = fakeLectureDependencies({ user: null });

  const access = await checkLectureAccess("12", dependencies);

  assert.equal(access.status, 401);
  assert.deepEqual(dependencies.lectureLookups, []);
});

test("checkLectureAccess returns 403 when the lecture belongs to another course", async () => {
  const dependencies = fakeLectureDependencies({ user: signedInUser });

  const access = await checkLectureAccess("12", dependencies);

  assert.equal(access.status, 403);
  assert.deepEqual(dependencies.lectureLookups, [{ userId: 3, lectureId: 12 }]);
});

test("checkLectureAccess returns 403 without querying when the id is malformed", async () => {
  const dependencies = fakeLectureDependencies({ user: signedInUser });

  const access = await checkLectureAccess("../12", dependencies);

  assert.equal(access.status, 403);
  assert.deepEqual(dependencies.lectureLookups, []);
});

test("checkLectureAccess returns the lecture and membership when the user is a member", async () => {
  const dependencies = fakeLectureDependencies({
    user: signedInUser,
    lecturesByMember: { "3:12": { lecture: scheduling, membership: student } },
  });

  const access = await checkLectureAccess("12", dependencies);

  assert.equal(access.allowed, true);
  assert.equal(access.lecture, scheduling);
  assert.equal(access.membership, student);
  assert.equal(pageActionForAccess(access), "show");
});
