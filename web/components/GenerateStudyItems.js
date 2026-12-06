"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";
import useJsonAction from "./useJsonAction.js";

export default function GenerateStudyItems({ lectureId, isSearchable }) {
  const router = useRouter();
  const [sharingConfirmed, setSharingConfirmed] = useState(false);
  const [queued, setQueued] = useState(false);
  const { busy, error, run } = useJsonAction("Generation was not queued. Please try again.");

  async function generate(event) {
    event.preventDefault();
    if (busy) {
      return;
    }
    const body = { confirmTranscriptSharing: sharingConfirmed };
    setQueued(await run(`/api/lectures/${lectureId}/generate`, "POST", body));
  }

  if (!isSearchable) {
    return (
      <p className={ui.muted}>Notes and a quiz can be generated once the lecture is searchable.</p>
    );
  }
  return (
    <form className={styles.generate} onSubmit={generate}>
      <p className={styles.generateText}>
        Generating sends this lecture&apos;s transcript to the AI provider. New drafts replace the
        current drafts; approved items stay.
      </p>
      <label className={styles.checkbox}>
        <input
          type="checkbox"
          checked={sharingConfirmed}
          onChange={(event) => setSharingConfirmed(event.target.checked)}
        />
        The lecturer agreed to sending this transcript to the AI provider.
      </label>
      <div className={styles.actions}>
        <button
          type="submit"
          className={ui.button}
          disabled={!sharingConfirmed}
          aria-disabled={busy}
        >
          Generate notes and quiz
        </button>
        <button type="button" className={ui.secondaryButton} onClick={() => router.refresh()}>
          Check progress
        </button>
      </div>
      <p className={error ? ui.error : ui.muted} role="status">
        {error || (queued && "Queued. The worker generates drafts in the background.")}
      </p>
    </form>
  );
}
