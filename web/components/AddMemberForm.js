"use client";

import { useState } from "react";
import styles from "./Manage.module.css";
import ui from "./ui.module.css";
import useJsonAction from "./useJsonAction.js";

export default function AddMemberForm({ courseId }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("student");
  const [added, setAdded] = useState("");
  const { busy, error, run } = useJsonAction("This person was not added. Please try again.");

  async function add(event) {
    event.preventDefault();
    if (busy) {
      return;
    }
    setAdded("");
    const succeeded = await run(`/api/courses/${courseId}/members`, "POST", { email, role });
    if (succeeded) {
      setAdded(`${email.trim().toLowerCase()} is now a ${role} of this course.`);
      setEmail("");
    }
  }

  return (
    <form className={styles.panel} onSubmit={add}>
      <h2 className={styles.panelHeading}>Add someone</h2>
      <p className={styles.hint}>
        They sign in with Google using this email. Adding someone who is already here changes their
        role.
      </p>
      <div className={styles.fieldRow}>
        <div className={styles.field}>
          <label htmlFor="member-role" className={styles.label}>
            Role
          </label>
          <select
            id="member-role"
            className={styles.input}
            value={role}
            onChange={(event) => setRole(event.target.value)}
          >
            <option value="student">Student</option>
            <option value="teacher">Teacher</option>
          </select>
        </div>
        <div className={styles.field}>
          <label htmlFor="member-email" className={styles.label}>
            Email
          </label>
          <input
            id="member-email"
            type="email"
            className={styles.input}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="off"
            required
          />
        </div>
      </div>
      <div className={styles.actions}>
        <button type="submit" className={ui.button} aria-disabled={busy}>
          {busy ? "Adding…" : "Add to course"}
        </button>
      </div>
      <p className={`${styles.status} ${error ? ui.error : ui.muted}`} role="status">
        {error || added}
      </p>
    </form>
  );
}
