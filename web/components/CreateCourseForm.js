"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import styles from "./Manage.module.css";
import ui from "./ui.module.css";

const FAILURE_MESSAGE = "The course was not created. Please try again.";

async function postCourse(course) {
  try {
    const response = await fetch("/api/courses", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(course),
    });
    const data = await response.json().catch(() => ({}));
    return response.ok ? { courseId: data.courseId } : { error: data.error ?? FAILURE_MESSAGE };
  } catch {
    return { error: FAILURE_MESSAGE };
  }
}

export default function CreateCourseForm({ adminEmail }) {
  const router = useRouter();
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [teacherEmail, setTeacherEmail] = useState(adminEmail);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function create(event) {
    event.preventDefault();
    if (busy) {
      return;
    }
    setBusy(true);
    const result = await postCourse({ code, title, teacherEmail });
    setBusy(false);
    if (result.error) {
      setError(result.error);
      return;
    }
    router.push(`/courses/${result.courseId}`);
  }

  return (
    <form className={styles.panel} onSubmit={create}>
      <div className={styles.field}>
        <label htmlFor="course-code" className={styles.label}>
          Course code
        </label>
        <input
          id="course-code"
          className={styles.input}
          value={code}
          onChange={(event) => setCode(event.target.value)}
          aria-describedby="course-code-hint"
          autoComplete="off"
          required
        />
        <p id="course-code-hint" className={styles.hint}>
          Letters, digits and hyphens, like CS-OS-2026.
        </p>
      </div>
      <div className={styles.field}>
        <label htmlFor="course-title" className={styles.label}>
          Course title
        </label>
        <input
          id="course-title"
          className={styles.input}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          required
        />
      </div>
      <div className={styles.field}>
        <label htmlFor="course-teacher" className={styles.label}>
          Teacher&apos;s email
        </label>
        <input
          id="course-teacher"
          type="email"
          className={styles.input}
          value={teacherEmail}
          onChange={(event) => setTeacherEmail(event.target.value)}
          aria-describedby="course-teacher-hint"
          required
        />
        <p id="course-teacher-hint" className={styles.hint}>
          The teacher signs in with Google using this email, then adds students and lectures.
        </p>
      </div>
      <div className={styles.actions}>
        <button type="submit" className={ui.button} aria-disabled={busy}>
          {busy ? "Creating course…" : "Create course"}
        </button>
      </div>
      <p className={`${styles.status} ${ui.error}`} role="status">
        {error}
      </p>
    </form>
  );
}
