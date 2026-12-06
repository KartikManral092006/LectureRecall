"use client";

import { useEffect, useRef, useState } from "react";
import ReviewActions from "./ReviewActions.js";
import ReviewFormButtons from "./ReviewFormButtons.js";
import ReviewItemHeader from "./ReviewItemHeader.js";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";
import useFocusTarget from "./useFocusTarget.js";
import useJsonAction from "./useJsonAction.js";

const SAVE_FAILED_MESSAGE = "The change was not saved. Please try again.";

function NoteEditForm({ note, busy, onSave, onCancel }) {
  const [heading, setHeading] = useState(note.heading);
  const [point, setPoint] = useState(note.point);
  const headingRef = useRef(null);

  useEffect(() => {
    headingRef.current.focus();
  }, []);

  function submit(event) {
    event.preventDefault();
    if (!busy) {
      onSave({ heading, point });
    }
  }

  return (
    <form className={styles.editForm} onSubmit={submit}>
      <label className={styles.field}>
        Heading
        <input
          ref={headingRef}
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
      <ReviewFormButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

export default function NoteReview({ note, listHeadingId }) {
  const [editing, setEditing] = useState(false);
  const { busy, error, run } = useJsonAction(SAVE_FAILED_MESSAGE);
  const [editButtonRef, focusEditButton] = useFocusTarget();
  const url = `/api/notes/${note.id}`;

  function stopEditing() {
    setEditing(false);
    focusEditButton();
  }

  async function save(fields) {
    if (await run(url, "PATCH", fields)) {
      stopEditing();
    }
  }

  async function remove() {
    if (await run(url, "DELETE")) {
      document.getElementById(listHeadingId)?.focus();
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
        <NoteEditForm note={note} busy={busy} onSave={save} onCancel={stopEditing} />
      ) : (
        <>
          <p className={styles.noteHeading}>{note.heading}</p>
          <p className={styles.itemText}>{note.point}</p>
          <ReviewActions
            itemId={`note-${note.id}`}
            status={note.status}
            busy={busy}
            editButtonRef={editButtonRef}
            onSetStatus={(status) => run(url, "PATCH", { status })}
            onEdit={() => setEditing(true)}
            onDelete={remove}
          />
        </>
      )}
      {error && (
        <p role="alert" className={ui.error}>
          {error}
        </p>
      )}
    </li>
  );
}
