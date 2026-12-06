"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";
import useFocusTarget from "./useFocusTarget.js";

function DeleteConfirmation({ itemId, busy, onDelete, onKeep }) {
  const keepButtonRef = useRef(null);
  const questionId = `delete-question-${itemId}`;

  useEffect(() => {
    keepButtonRef.current.focus();
  }, []);

  return (
    <div className={styles.actions}>
      <span id={questionId}>Delete this item for good?</span>
      <button
        type="button"
        className={ui.button}
        aria-describedby={questionId}
        aria-disabled={busy}
        onClick={busy ? undefined : onDelete}
      >
        Yes, delete
      </button>
      <button
        ref={keepButtonRef}
        type="button"
        className={ui.secondaryButton}
        aria-describedby={questionId}
        onClick={onKeep}
      >
        Keep it
      </button>
    </div>
  );
}

export default function ReviewActions({
  itemId,
  status,
  busy,
  editButtonRef,
  onSetStatus,
  onEdit,
  onDelete,
}) {
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleteButtonRef, focusDeleteButton] = useFocusTarget();
  const isDraft = status === "draft";

  function keepItem() {
    setConfirmingDelete(false);
    focusDeleteButton();
  }

  if (confirmingDelete) {
    return <DeleteConfirmation itemId={itemId} busy={busy} onDelete={onDelete} onKeep={keepItem} />;
  }
  return (
    <div className={styles.actions}>
      <button
        type="button"
        className={isDraft ? ui.button : ui.secondaryButton}
        aria-disabled={busy}
        onClick={busy ? undefined : () => onSetStatus(isDraft ? "approved" : "draft")}
      >
        {isDraft ? "Approve" : "Back to draft"}
      </button>
      <button ref={editButtonRef} type="button" className={ui.secondaryButton} onClick={onEdit}>
        Edit
      </button>
      <button
        ref={deleteButtonRef}
        type="button"
        className={ui.secondaryButton}
        onClick={() => setConfirmingDelete(true)}
      >
        Delete
      </button>
    </div>
  );
}
