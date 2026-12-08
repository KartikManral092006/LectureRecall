const COURSE_CODE_PATTERN = /^[A-Z0-9][A-Z0-9-]{1,39}$/;
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MEMBER_ROLES = ["student", "teacher"];

export function normalizeCourseCode(rawCode) {
  const code = String(rawCode ?? "")
    .trim()
    .toUpperCase();
  if (!COURSE_CODE_PATTERN.test(code)) {
    throw new Error(
      `Course code "${code}" is not valid. Use 2-40 letters, digits or hyphens, like CS-OS-2026.`,
    );
  }
  return code;
}

export function normalizeCourseTitle(rawTitle) {
  const title = String(rawTitle ?? "").trim();
  if (!title) {
    throw new Error("Course title must not be empty.");
  }
  return title;
}

export function normalizeEmail(rawEmail) {
  const email = String(rawEmail ?? "")
    .trim()
    .toLowerCase();
  if (!EMAIL_PATTERN.test(email)) {
    throw new Error(`"${email}" is not a valid email address.`);
  }
  return email;
}

export function normalizeRole(rawRole) {
  const role = String(rawRole ?? "")
    .trim()
    .toLowerCase();
  if (!MEMBER_ROLES.includes(role)) {
    throw new Error(`Role must be one of: ${MEMBER_ROLES.join(", ")}.`);
  }
  return role;
}

export function placeholderNameFromEmail(email) {
  return email.split("@")[0];
}

export async function findMembership(database, userId, courseId) {
  const result = await database.query(
    `SELECT courses.id AS course_id, courses.code, courses.title, course_members.role
       FROM course_members
       JOIN courses ON courses.id = course_members.course_id
      WHERE course_members.user_id = $1 AND course_members.course_id = $2`,
    [userId, courseId],
  );
  if (result.rows.length === 0) {
    return null;
  }
  const row = result.rows[0];
  return { courseId: row.course_id, code: row.code, title: row.title, role: row.role };
}

export async function listCoursesForUser(database, userId) {
  const result = await database.query(
    `SELECT courses.id AS course_id, courses.code, courses.title, course_members.role
       FROM course_members
       JOIN courses ON courses.id = course_members.course_id
      WHERE course_members.user_id = $1
      ORDER BY courses.code`,
    [userId],
  );
  return result.rows.map((row) => ({
    courseId: row.course_id,
    code: row.code,
    title: row.title,
    role: row.role,
  }));
}

export async function createCourse(database, { code, title }) {
  const result = await database.query(
    "INSERT INTO courses (code, title) VALUES ($1, $2) RETURNING id, code, title",
    [normalizeCourseCode(code), normalizeCourseTitle(title)],
  );
  return result.rows[0];
}

export async function findCourseByCode(database, code) {
  const result = await database.query("SELECT id, code, title FROM courses WHERE code = $1", [
    code,
  ]);
  return result.rows[0] ?? null;
}

async function findOrCreateUserByEmail(database, email) {
  const existing = await database.query("SELECT id, email FROM users WHERE email = $1", [email]);
  if (existing.rows.length > 0) {
    return { ...existing.rows[0], created: false };
  }
  const inserted = await database.query(
    "INSERT INTO users (name, email, email_verified) VALUES ($1, $2, true) RETURNING id, email",
    [placeholderNameFromEmail(email), email],
  );
  return { ...inserted.rows[0], created: true };
}

async function saveMembership(database, courseId, userId, role) {
  await database.query(
    `INSERT INTO course_members (course_id, user_id, role)
     VALUES ($1, $2, $3)
     ON CONFLICT (course_id, user_id) DO UPDATE SET role = EXCLUDED.role`,
    [courseId, userId, role],
  );
}

export async function addMemberToCourse(database, courseId, { email, role }) {
  const normalizedEmail = normalizeEmail(email);
  const normalizedRole = normalizeRole(role);
  const user = await findOrCreateUserByEmail(database, normalizedEmail);
  await saveMembership(database, courseId, user.id, normalizedRole);
  return { userId: user.id, email: user.email, role: normalizedRole, userCreated: user.created };
}

export async function addCourseMember(database, { courseCode, email, role }) {
  const code = normalizeCourseCode(courseCode);
  const course = await findCourseByCode(database, code);
  if (!course) {
    throw new Error(`No course with code ${code}. Create it first with npm run create-course.`);
  }
  const member = await addMemberToCourse(database, course.id, { email, role });
  return { course, email: member.email, role: member.role, userCreated: member.userCreated };
}

export async function listCourseMembers(database, courseId) {
  const result = await database.query(
    `SELECT users.id, users.name, users.email, course_members.role,
            EXISTS (SELECT 1 FROM accounts WHERE accounts.user_id = users.id) AS has_signed_in
       FROM course_members
       JOIN users ON users.id = course_members.user_id
      WHERE course_members.course_id = $1
      ORDER BY course_members.role DESC, users.email`,
    [courseId],
  );
  return result.rows.map((row) => ({
    userId: row.id,
    name: row.name,
    email: row.email,
    role: row.role,
    hasSignedIn: row.has_signed_in,
  }));
}

export async function removeCourseMember(database, courseId, userId) {
  const result = await database.query(
    "DELETE FROM course_members WHERE course_id = $1 AND user_id = $2",
    [courseId, userId],
  );
  return result.rowCount > 0;
}

export async function createCourseWithTeacher(database, { code, title, teacherEmail }) {
  await database.query("BEGIN");
  try {
    const course = await createCourse(database, { code, title });
    await addMemberToCourse(database, course.id, { email: teacherEmail, role: "teacher" });
    await database.query("COMMIT");
    return course;
  } catch (error) {
    await database.query("ROLLBACK");
    throw error;
  }
}
