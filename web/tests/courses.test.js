import assert from "node:assert/strict";
import { test } from "node:test";
import {
  addCourseMember,
  findMembership,
  listCoursesForUser,
  normalizeCourseCode,
  normalizeCourseTitle,
  normalizeEmail,
  normalizeRole,
  placeholderNameFromEmail,
} from "../lib/courses.js";

class FakeCourseDatabase {
  constructor({ courses = [], users = [], memberships = [] } = {}) {
    this.courses = courses;
    this.users = users;
    this.memberships = memberships;
  }

  async query(sql, parameters) {
    if (sql.startsWith("SELECT id, code, title FROM courses")) {
      return { rows: this.courses.filter((course) => course.code === parameters[0]) };
    }
    if (sql.startsWith("SELECT id, email FROM users")) {
      return { rows: this.users.filter((user) => user.email === parameters[0]) };
    }
    if (sql.startsWith("INSERT INTO users")) {
      const user = { id: this.users.length + 1, name: parameters[0], email: parameters[1] };
      this.users.push(user);
      return { rows: [{ id: user.id, email: user.email }] };
    }
    if (sql.includes("INSERT INTO course_members")) {
      const [courseId, userId, role] = parameters;
      this.memberships = this.memberships.filter(
        (membership) => !(membership.courseId === courseId && membership.userId === userId),
      );
      this.memberships.push({ courseId, userId, role });
      return { rows: [] };
    }
    if (sql.includes("FROM course_members")) {
      const [userId, courseId] = parameters;
      const membership = this.memberships.find(
        (candidate) => candidate.userId === userId && candidate.courseId === courseId,
      );
      if (!membership) {
        return { rows: [] };
      }
      const course = this.courses.find((candidate) => candidate.id === courseId);
      return {
        rows: [
          { course_id: course.id, code: course.code, title: course.title, role: membership.role },
        ],
      };
    }
    throw new Error(`Unexpected query: ${sql}`);
  }
}

const operatingSystems = { id: 1, code: "CS-OS", title: "Operating Systems" };

test("normalizeCourseCode trims and upper-cases the code when it is valid", () => {
  assert.equal(normalizeCourseCode("  cs-os-2026 "), "CS-OS-2026");
});

test("normalizeCourseCode rejects the code when it has spaces or symbols", () => {
  for (const rawCode of ["CS OS", "CS_OS", "-CS", "C", "", undefined]) {
    assert.throws(() => normalizeCourseCode(rawCode), /not valid/, `for ${rawCode}`);
  }
});

test("normalizeEmail trims and lower-cases the address when it is valid", () => {
  assert.equal(normalizeEmail("  Asha.K@Example.COM "), "asha.k@example.com");
});

test("normalizeEmail rejects the text when it is not an email address", () => {
  for (const rawEmail of ["asha", "asha@", "@example.com", "asha @example.com", ""]) {
    assert.throws(() => normalizeEmail(rawEmail), /not a valid email/, `for ${rawEmail}`);
  }
});

test("normalizeRole accepts the role only when it is student or teacher", () => {
  assert.equal(normalizeRole(" Teacher "), "teacher");
  assert.equal(normalizeRole("student"), "student");
  assert.throws(() => normalizeRole("admin"), /Role must be one of: student, teacher/);
});

test("placeholderNameFromEmail uses the part before the at sign when given an email", () => {
  assert.equal(placeholderNameFromEmail("asha.k@example.com"), "asha.k");
});

test("addCourseMember creates a verified user when the email is new", async () => {
  const database = new FakeCourseDatabase({ courses: [operatingSystems] });

  const result = await addCourseMember(database, {
    courseCode: "cs-os",
    email: "New.Student@Example.com",
    role: "student",
  });

  assert.equal(result.userCreated, true);
  assert.equal(result.email, "new.student@example.com");
  assert.deepEqual(database.memberships, [{ courseId: 1, userId: 1, role: "student" }]);
});

test("addCourseMember reuses the user and updates their role when the email exists", async () => {
  const database = new FakeCourseDatabase({
    courses: [operatingSystems],
    users: [{ id: 5, name: "Ravi", email: "ravi@example.com" }],
    memberships: [{ courseId: 1, userId: 5, role: "student" }],
  });

  const result = await addCourseMember(database, {
    courseCode: "CS-OS",
    email: "ravi@example.com",
    role: "teacher",
  });

  assert.equal(result.userCreated, false);
  assert.equal(database.users.length, 1);
  assert.deepEqual(database.memberships, [{ courseId: 1, userId: 5, role: "teacher" }]);
});

test("addCourseMember refuses when the course does not exist", async () => {
  const database = new FakeCourseDatabase();

  await assert.rejects(
    addCourseMember(database, { courseCode: "CS-NONE", email: "a@b.com", role: "student" }),
    /No course with code CS-NONE/,
  );
});

test("findMembership returns the course and role when the user is a member", async () => {
  const database = new FakeCourseDatabase({
    courses: [operatingSystems],
    memberships: [{ courseId: 1, userId: 5, role: "student" }],
  });

  assert.deepEqual(await findMembership(database, 5, 1), {
    courseId: 1,
    code: "CS-OS",
    title: "Operating Systems",
    role: "student",
  });
});

test("findMembership returns null when the user is not a member", async () => {
  const database = new FakeCourseDatabase({ courses: [operatingSystems] });

  assert.equal(await findMembership(database, 9, 1), null);
});

test("normalizeCourseTitle trims the title and refuses it when it is empty", () => {
  assert.equal(normalizeCourseTitle("  Operating Systems "), "Operating Systems");
  assert.throws(() => normalizeCourseTitle("   "), /must not be empty/);
  assert.throws(() => normalizeCourseTitle(undefined), /must not be empty/);
});

test("listCoursesForUser returns the user's courses with their role when they are a member", async () => {
  const queries = [];
  const database = {
    async query(sql, parameters) {
      queries.push({ sql, parameters });
      return {
        rows: [
          { course_id: 4, code: "CS-DB-2026", title: "Databases", role: "teacher" },
          { course_id: 7, code: "CS-OS-2026", title: "Operating Systems", role: "student" },
        ],
      };
    },
  };

  const courses = await listCoursesForUser(database, 12);

  assert.deepEqual(queries[0].parameters, [12]);
  assert.match(queries[0].sql, /WHERE course_members\.user_id = \$1/);
  assert.deepEqual(courses, [
    { courseId: 4, code: "CS-DB-2026", title: "Databases", role: "teacher" },
    { courseId: 7, code: "CS-OS-2026", title: "Operating Systems", role: "student" },
  ]);
});
