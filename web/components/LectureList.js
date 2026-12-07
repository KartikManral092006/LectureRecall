import Link from "next/link";
import { lecturePagePath, lectureStatusLabel } from "@/lib/lectures.js";
import { formatDuration } from "@/lib/time.js";
import styles from "./LectureList.module.css";
import ui from "./ui.module.css";

export default function LectureList({ lectures }) {
  if (lectures.length === 0) {
    return <p className={ui.muted}>No lectures have been imported yet.</p>;
  }
  return (
    <ol className={styles.list}>
      {lectures.map((lecture) => (
        <li key={lecture.id}>
          <Link href={lecturePagePath(lecture.id)} className={styles.row}>
            <span className={styles.number}>
              <span className={styles.numberLabel}>Lecture </span>
              {lecture.number}
            </span>
            <span className={styles.details}>
              <span className={styles.title}>{lecture.title}</span>
              <span className={styles.meta}>{formatDuration(lecture.durationSeconds)} long</span>
            </span>
            <span className={styles.status}>{lectureStatusLabel(lecture.status)}</span>
          </Link>
        </li>
      ))}
    </ol>
  );
}
