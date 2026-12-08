import assert from "node:assert/strict";
import { test } from "node:test";
import { NOT_A_MEMBER_MESSAGE, SIGN_IN_REQUIRED_MESSAGE } from "../lib/access.js";
import {
  NOT_AN_ADMIN_MESSAGE,
  NOT_A_COURSE_TEACHER_MESSAGE,
  NOT_A_MEMBER_TO_REMOVE_MESSAGE,
  OWN_MEMBERSHIP_MESSAGE,
  readCourseForm,
  readMemberForm,
  respondToAddMember,
  respondToCreateCourse,
  respondToRemoveMember,
} from "../lib/course-management.js";

const admin = { id: 1, name: "Owner", email: "Owner@Example.com" };
const teacher = { id: 3, name: "Asha", email: "asha@example.com" };
const student = { id: 4, name: "Ravi", email: "ravi@example.com" };
const memberships = {
  3: { courseId: 7, code: "CS-OS", title: "Operating Systems", role: "teacher" },
  4: { courseId: 7, code: "CS-OS", title: "Operating Systems", role: "student" },
};

function jsonRequest(body) {
  return new Request("http://localhost:3000/api/courses", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function createCourseAs(user, body, createCourse = async () => ({ id: 9 })) {
  return respondToCreateCourse({
    request: jsonRequest(body),
    getCurrentUser: async () => user,
    adminEmails: ["owner@example.com"],
    createCourse,
  });
}

const validCourse = { code: "cs-os-2026", title: " Operating Systems ", teacherEmail: "A@B.com" };

test("readCourseForm normalizes every field when the form is valid", () => {
  assert.deepEqual(readCourseForm(validCourse), {
    ok: true,
    course: { code: "CS-OS-2026", title: "Operating Systems", teacherEmail: "a@b.com" },
  });
});

test("readCourseForm explains the problem when the code has spaces", () => {
  const form = readCourseForm({ ...validCourse, code: "CS OS" });

  assert.equal(form.ok, false);
  assert.match(form.message, /not valid/);
});

test("readMemberForm refuses the role when it is not student or teacher", () => {
  const form = readMemberForm({ email: "a@b.com", role: "admin" });

  assert.equal(form.ok, false);
  assert.match(form.message, /Role must be one of/);
});

test("respondToCreateCourse asks to sign in when nobody is signed in", async () => {
  const response = await createCourseAs(null, validCourse);

  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGN_IN_REQUIRED_MESSAGE });
});

test("respondToCreateCourse refuses when the user is not an admin", async () => {
  const response = await createCourseAs(teacher, validCourse);

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_AN_ADMIN_MESSAGE });
});

test("respondToCreateCourse creates the course when an admin sends a valid form", async () => {
  const created = [];
  const response = await createCourseAs(admin, validCourse, async (course) => {
    created.push(course);
    return { id: 9 };
  });

  assert.equal(response.status, 201);
  assert.deepEqual(await response.json(), { courseId: 9 });
  assert.deepEqual(created, [
    { code: "CS-OS-2026", title: "Operating Systems", teacherEmail: "a@b.com" },
  ]);
});

test("respondToCreateCourse returns 400 without saving when the form is invalid", async () => {
  const response = await createCourseAs(admin, { ...validCourse, title: " " }, async () => {
    throw new Error("must not be called");
  });

  assert.equal(response.status, 400);
});

test("respondToCreateCourse returns 409 when the code is already used", async () => {
  const response = await createCourseAs(admin, validCourse, async () => {
    throw Object.assign(new Error("duplicate key"), { code: "23505" });
  });

  assert.equal(response.status, 409);
  assert.match((await response.json()).error, /CS-OS-2026 already exists/);
});

async function addMemberAs(user, body) {
  const added = [];
  const response = await respondToAddMember({
    rawCourseId: "7",
    request: jsonRequest(body),
    getCurrentUser: async () => user,
    findMembership: async (userId) => memberships[userId] ?? null,
    addMember: async (courseId, member) => {
      added.push({ courseId, ...member });
      return { ...member, userCreated: true };
    },
  });
  return { response, added };
}

test("respondToAddMember adds the person when a teacher sends a valid form", async () => {
  const { response, added } = await addMemberAs(teacher, { email: "New@B.com", role: "student" });

  assert.equal(response.status, 201);
  assert.deepEqual(await response.json(), {
    email: "new@b.com",
    role: "student",
    userCreated: true,
  });
  assert.deepEqual(added, [{ courseId: 7, email: "new@b.com", role: "student" }]);
});

test("respondToAddMember refuses when the user is a student of the course", async () => {
  const { response, added } = await addMemberAs(student, { email: "x@b.com", role: "teacher" });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_A_COURSE_TEACHER_MESSAGE });
  assert.deepEqual(added, []);
});

test("respondToAddMember refuses when the user is not a member of the course", async () => {
  const outsider = { id: 8, name: "Out", email: "out@example.com" };
  const { response } = await addMemberAs(outsider, { email: "x@b.com", role: "student" });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_A_MEMBER_MESSAGE });
});

test("respondToAddMember refuses when a teacher tries to change their own role", async () => {
  const { response, added } = await addMemberAs(teacher, {
    email: "ASHA@example.com",
    role: "student",
  });

  assert.equal(response.status, 409);
  assert.deepEqual(await response.json(), { error: OWN_MEMBERSHIP_MESSAGE });
  assert.deepEqual(added, []);
});

async function removeMemberAs(user, rawUserId, removed = true) {
  const calls = [];
  const response = await respondToRemoveMember({
    rawCourseId: "7",
    rawUserId,
    getCurrentUser: async () => user,
    findMembership: async (userId) => memberships[userId] ?? null,
    removeMember: async (courseId, userId) => {
      calls.push({ courseId, userId });
      return removed;
    },
  });
  return { response, calls };
}

test("respondToRemoveMember removes the person when a teacher asks", async () => {
  const { response, calls } = await removeMemberAs(teacher, "4");

  assert.equal(response.status, 204);
  assert.deepEqual(calls, [{ courseId: 7, userId: 4 }]);
});

test("respondToRemoveMember refuses when a teacher tries to remove themselves", async () => {
  const { response, calls } = await removeMemberAs(teacher, "3");

  assert.equal(response.status, 409);
  assert.deepEqual(calls, []);
});

test("respondToRemoveMember returns 404 when the person is not in the course", async () => {
  const { response } = await removeMemberAs(teacher, "55", false);

  assert.equal(response.status, 404);
  assert.deepEqual(await response.json(), { error: NOT_A_MEMBER_TO_REMOVE_MESSAGE });
});

test("respondToRemoveMember returns 404 without a query when the user id is malformed", async () => {
  const { response, calls } = await removeMemberAs(teacher, "abc");

  assert.equal(response.status, 404);
  assert.deepEqual(calls, []);
});

test("respondToRemoveMember refuses when the user is a student of the course", async () => {
  const { response, calls } = await removeMemberAs(student, "3");

  assert.equal(response.status, 403);
  assert.deepEqual(calls, []);
});
