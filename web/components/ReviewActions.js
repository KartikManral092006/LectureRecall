"use client";

import { useState } from "react";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";

export default function ReviewActions({ status, busy, onSetStatus, onEdit, onDelete }) {
  const [confirmingDelete, setConfirmingDelete] = useState(false);

  if (confirmingDelete) {
    return (
      <div className={styles.actions}>
        <span>Delete this item for good?</span>
        <button type="button" className={ui.button} disabled={busy} onClick={onDelete}>
          Yes, delete
        </button>
        <button
          type="button"
          className={ui.secondaryButton}
          onClick={() => setConfirmingDelete(false)}
        >
          Keep it
        </button>
      </div>
    );
  }
  return (
    <div className={styles.actions}>
      {status === "draft" ? (
        <button
          type="button"
          className={ui.button}
          disabled={busy}
          onClick={() => onSetStatus("approved")}
        >
          Approve
        </button>
      ) : (
        <button
          type="button"
          className={ui.secondaryButton}
          disabled={busy}
          onClick={() => onSetStatus("draft")}
        >
          Back to draft
        </button>
      )}
      <button type="button" className={ui.secondaryButton} disabled={busy} onClick={onEdit}>
        Edit
      </button>
      <button
        type="button"
        className={ui.secondaryButton}
        disabled={busy}
        onClick={() => setConfirmingDelete(true)}
      >
        Delete
      </button>
    </div>
  );
}
