"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { readVideoDuration, sendJson, uploadPieces } from "./lectureUploadClient.js";
import styles from "./Manage.module.css";
import ui from "./ui.module.css";

const UNREADABLE_VIDEO_MESSAGE =
  "This browser cannot play this file, so students could not watch it either. " +
  "Choose an .mp4 file with H.264 video.";
const MEGABYTE = 1024 * 1024;

function formatMegabytes(bytes) {
  return `${(bytes / MEGABYTE).toFixed(0)} MB`;
}

function useLeaveWarning(active) {
  useEffect(() => {
    if (!active) {
      return undefined;
    }
    function warn(event) {
      event.preventDefault();
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [active]);
}

function UploadProgress({ receivedBytes, totalBytes }) {
  const percent = totalBytes === 0 ? 0 : Math.floor((receivedBytes / totalBytes) * 100);
  return (
    <div className={styles.field}>
      <span id="upload-progress-label" className={styles.label}>
        Uploaded {formatMegabytes(receivedBytes)} of {formatMegabytes(totalBytes)} ({percent}%)
      </span>
      <progress
        className={styles.progress}
        aria-labelledby="upload-progress-label"
        value={receivedBytes}
        max={totalBytes}
      />
    </div>
  );
}

function UploadFinished({ courseId, lectureNumber, processingStarted }) {
  return (
    <div className={styles.panel}>
      <h2 className={styles.panelHeading}>Lecture {lectureNumber} is uploaded</h2>
      {processingStarted ? (
        <p className={styles.hint}>
          Transcription has started, and you can close this page. A long lecture takes a while; it
          shows as &ldquo;Searchable&rdquo; when students can search it.
        </p>
      ) : (
        <p className={styles.hint}>
          It shows as &ldquo;Waiting to be processed&rdquo; until it has been transcribed and
          indexed, then as &ldquo;Searchable&rdquo;.
        </p>
      )}
      <div className={styles.actions}>
        <Link href={`/courses/${courseId}`} className={ui.button}>
          Back to the course
        </Link>
      </div>
    </div>
  );
}

export default function UploadLectureForm({ courseId, suggestedNumber }) {
  const [file, setFile] = useState(null);
  const [durationSeconds, setDurationSeconds] = useState(null);
  const [lectureNumber, setLectureNumber] = useState(String(suggestedNumber));
  const [title, setTitle] = useState("");
  const [permissionConfirmed, setPermissionConfirmed] = useState(false);
  const [phase, setPhase] = useState("choosing");
  const [receivedBytes, setReceivedBytes] = useState(0);
  const [uploadId, setUploadId] = useState(null);
  const [processingStarted, setProcessingStarted] = useState(false);
  const [message, setMessage] = useState({ text: "", isError: false });
  useLeaveWarning(phase === "uploading");

  async function chooseFile(event) {
    const chosen = event.target.files?.[0] ?? null;
    setFile(chosen);
    setDurationSeconds(null);
    setMessage({ text: "", isError: false });
    if (chosen) {
      const duration = await readVideoDuration(chosen);
      setDurationSeconds(duration);
      setMessage({ text: duration === null ? UNREADABLE_VIDEO_MESSAGE : "", isError: true });
    }
  }

  async function startUpload() {
    return sendJson(`/api/courses/${courseId}/uploads`, "POST", {
      lectureNumber,
      title,
      fileName: file.name,
      sizeBytes: file.size,
      durationSeconds,
      confirmPermission: permissionConfirmed,
    });
  }

  function stopWithMessage(text) {
    setPhase("paused");
    setMessage({ text, isError: true });
  }

  async function upload(event) {
    event.preventDefault();
    if (phase === "uploading" || !file || durationSeconds === null) {
      return;
    }
    setPhase("uploading");
    setMessage({ text: "Uploading. Keep this page open until it finishes.", isError: false });
    const started = await startUpload();
    if (!started.ok) {
      stopWithMessage(started.data.error ?? "The upload did not start. Please try again.");
      return;
    }
    setUploadId(started.data.uploadId);
    setReceivedBytes(started.data.receivedBytes);
    const sent = await uploadPieces({
      file,
      uploadId: started.data.uploadId,
      receivedBytes: started.data.receivedBytes,
      pieceBytes: started.data.pieceBytes,
      onProgress: setReceivedBytes,
    });
    if (!sent.ok) {
      stopWithMessage(sent.error);
      return;
    }
    const finished = await sendJson(`/api/uploads/${started.data.uploadId}/finish`, "POST");
    if (!finished.ok) {
      stopWithMessage(finished.data.error ?? "The upload could not be finished. Try again.");
      return;
    }
    setProcessingStarted(finished.data.processingStarted === true);
    setPhase("done");
  }

  async function cancelUpload() {
    await sendJson(`/api/uploads/${uploadId}`, "DELETE");
    setUploadId(null);
    setReceivedBytes(0);
    setPhase("choosing");
    setMessage({ text: "The upload was cancelled and its data deleted.", isError: false });
  }

  if (phase === "done") {
    return (
      <UploadFinished
        courseId={courseId}
        lectureNumber={lectureNumber}
        processingStarted={processingStarted}
      />
    );
  }
  const uploading = phase === "uploading";
  const canUpload = file !== null && durationSeconds !== null && permissionConfirmed;
  return (
    <form className={styles.panel} onSubmit={upload}>
      <div className={styles.field}>
        <label htmlFor="lecture-file" className={styles.label}>
          Video file
        </label>
        <input
          id="lecture-file"
          type="file"
          accept="video/mp4,video/webm,.mp4,.webm"
          className={styles.fileInput}
          onChange={chooseFile}
          aria-describedby="lecture-file-hint"
          disabled={uploading}
          required
        />
        <p id="lecture-file-hint" className={styles.hint}>
          An .mp4 or .webm file of at most 4 GB. If an upload stopped, choose the same file again to
          continue it.
        </p>
      </div>
      <div className={styles.fieldRow}>
        <div className={styles.field}>
          <label htmlFor="lecture-number" className={styles.label}>
            Lecture number
          </label>
          <input
            id="lecture-number"
            type="number"
            min="1"
            inputMode="numeric"
            className={styles.input}
            value={lectureNumber}
            onChange={(event) => setLectureNumber(event.target.value)}
            disabled={uploading}
            required
          />
        </div>
        <div className={styles.field}>
          <label htmlFor="lecture-title" className={styles.label}>
            Title
          </label>
          <input
            id="lecture-title"
            className={styles.input}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            disabled={uploading}
            required
          />
        </div>
      </div>
      <label className={styles.checkbox}>
        <input
          type="checkbox"
          checked={permissionConfirmed}
          onChange={(event) => setPermissionConfirmed(event.target.checked)}
          disabled={uploading}
        />
        The lecturer agreed to this recording being used in LectureRecall.
      </label>
      {(uploading || receivedBytes > 0) && file && (
        <UploadProgress receivedBytes={receivedBytes} totalBytes={file.size} />
      )}
      <div className={styles.actions}>
        <button type="submit" className={ui.button} disabled={!canUpload} aria-disabled={uploading}>
          {uploading ? "Uploading…" : "Upload lecture"}
        </button>
        {phase === "paused" && uploadId !== null && (
          <button type="button" className={ui.secondaryButton} onClick={cancelUpload}>
            Cancel upload
          </button>
        )}
      </div>
      <p className={`${styles.status} ${message.isError ? ui.error : ui.muted}`} role="status">
        {message.text}
      </p>
    </form>
  );
}
