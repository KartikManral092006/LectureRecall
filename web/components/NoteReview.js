"use client";

import { useState } from "react";
import ReviewActions from "./ReviewActions.js";
import ReviewItemHeader from "./ReviewItemHeader.js";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";
import useReviewAction from "./useReviewAction.js";

function NoteEditForm({ note, busy, onSave, onCancel }) {
  const [heading, setHeading] = useState(note.heading);
  const [point, setPoint] = useState(note.point);

  function submit(event) {
    event.preventDefault();
    onSave({ heading, point });
  }

  return (
    <form className={styles.editForm} onSubmit={submit}>
      <label className={styles.field}>
        Heading
        <input
          className={styles.input}
          value={heading}
          required
          onChange={(event) => setHeading(event.target.value)}
        />
      </label>
      <label className={styles.field}>
        Point
        <textarea
          className={styles.textarea}
          value={point}
          required
          rows={3}
          onChange={(event) => setPoint(event.target.value)}
        />
      </label>
      <div className={styles.actions}>
        <button type="submit" className={ui.button} disabled={busy}>
          Save
        </button>
        <button type="button" className={ui.secondaryButton} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export default function NoteReview({ note }) {
  const [editing, setEditing] = useState(false);
  const { busy, error, run } = useReviewAction();
  const url = `/api/notes/${note.id}`;

  async function save(fields) {
    if (await run(url, "PATCH", fields)) {
      setEditing(false);
    }
  }

  return (
    <li className={styles.item}>
      <ReviewItemHeader
        status={note.status}
        edited={note.edited}
        momentHref={note.momentHref}
        momentLabel={note.momentLabel}
      />
      {editing ? (
        <NoteEditForm note={note} busy={busy} onSave={save} onCancel={() => setEditing(false)} />
      ) : (
        <>
          <p className={styles.noteHeading}>{note.heading}</p>
          <p className={styles.itemText}>{note.point}</p>
          <ReviewActions
            status={note.status}
            busy={busy}
            onSetStatus={(status) => run(url, "PATCH", { status })}
            onEdit={() => setEditing(true)}
            onDelete={() => run(url, "DELETE")}
          />
        </>
      )}
      {error && <p className={ui.error}>{error}</p>}
    </li>
  );
}
