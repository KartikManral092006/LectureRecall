"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./Manage.module.css";
import ui from "./ui.module.css";
import useJsonAction from "./useJsonAction.js";

function KeepButton({ questionId, onKeep }) {
  const buttonRef = useRef(null);

  useEffect(() => {
    buttonRef.current.focus();
  }, []);

  return (
    <button
      ref={buttonRef}
      type="button"
      className={ui.secondaryButton}
      aria-describedby={questionId}
      onClick={onKeep}
    >
      Keep
    </button>
  );
}

function RemoveMember({ courseId, member }) {
  const [confirming, setConfirming] = useState(false);
  const { busy, error, run } = useJsonAction("This person was not removed. Please try again.");
  const questionId = `remove-question-${member.userId}`;

  if (!confirming) {
    return (
      <button
        type="button"
        className={ui.secondaryButton}
        aria-label={`Remove ${member.email}`}
        onClick={() => setConfirming(true)}
      >
        Remove
      </button>
    );
  }
  return (
    <div className={styles.actions}>
      <span id={questionId}>Remove {member.email} from this course?</span>
      <button
        type="button"
        className={ui.button}
        aria-describedby={questionId}
        aria-disabled={busy}
        onClick={
          busy
            ? undefined
            : () => run(`/api/courses/${courseId}/members/${member.userId}`, "DELETE")
        }
      >
        Yes, remove
      </button>
      <KeepButton questionId={questionId} onKeep={() => setConfirming(false)} />
      {error && (
        <span className={ui.error} role="status">
          {error}
        </span>
      )}
    </div>
  );
}

export default function MemberList({ courseId, members, currentUserId }) {
  return (
    <ul className={styles.members}>
      {members.map((member) => (
        <li key={member.userId} className={styles.member}>
          <div>
            <p className={styles.memberName}>{member.name}</p>
            <p className={styles.memberMeta}>
              <span>{member.email}</span>
              <span className={ui.badge}>{member.role}</span>
              {!member.hasSignedIn && <span>has not signed in yet</span>}
            </p>
          </div>
          {member.userId === currentUserId ? (
            <span className={ui.muted}>You</span>
          ) : (
            <RemoveMember courseId={courseId} member={member} />
          )}
        </li>
      ))}
    </ul>
  );
}
