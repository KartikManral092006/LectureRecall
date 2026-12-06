"use client";

import { formatDuration } from "@/lib/time.js";
import styles from "./NotesPanel.module.css";

function NoteGroup({ group, onSelectMoment }) {
  return (
    <div className={styles.group}>
      <h3 className={styles.groupHeading}>{group.heading}</h3>
      <ul className={styles.points}>
        {group.notes.map((note) => (
          <li key={note.id} className={styles.point}>
            <button
              type="button"
              className={styles.time}
              title="Play the lecture from this moment"
              onClick={() => onSelectMoment(note.startSeconds)}
            >
              {formatDuration(note.startSeconds)}
            </button>
            <span>{note.point}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function NotesPanel({ noteGroups, onSelectMoment }) {
  return (
    <section className={styles.panel} aria-labelledby="notes-heading">
      <h2 id="notes-heading" className={styles.heading}>
        Notes
      </h2>
      {noteGroups.length === 0 ? (
        <p className={styles.message}>No notes for this lecture yet.</p>
      ) : (
        noteGroups.map((group) => (
          <NoteGroup key={group.notes[0].id} group={group} onSelectMoment={onSelectMoment} />
        ))
      )}
    </section>
  );
}
