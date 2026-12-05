import Link from "next/link";
import LecturePlayer from "@/components/LecturePlayer.js";
import ui from "@/components/ui.module.css";
import { requireLectureMemberForPage } from "@/lib/course-access.js";
import {
  formatDuration,
  lecturePagePath,
  lectureStatusLabel,
  lectureVideoUrl,
  parseStartSeconds,
  startSecondsWithinLecture,
} from "@/lib/lectures.js";
import styles from "./page.module.css";

export default async function LecturePage({ params, searchParams }) {
  const { lectureId } = await params;
  const { t } = await searchParams;
  const requestedStartSeconds = parseStartSeconds(t);
  const returnPath = lecturePagePath(lectureId, requestedStartSeconds);
  const { lecture, membership } = await requireLectureMemberForPage(lectureId, returnPath);
  const startSeconds = startSecondsWithinLecture(requestedStartSeconds, lecture.durationSeconds);
  return (
    <main className={ui.page}>
      <Link href={`/courses/${membership.courseId}`} className={styles.courseLink}>
        {membership.code} · {membership.title}
      </Link>
      <h1 className={ui.title}>{lecture.title}</h1>
      <p className={ui.muted}>
        Lecture {lecture.number} · {formatDuration(lecture.durationSeconds)} ·{" "}
        <span className={ui.badge}>{lectureStatusLabel(lecture.status)}</span>
      </p>
      <LecturePlayer
        videoUrl={lectureVideoUrl(lecture.id)}
        startSeconds={startSeconds}
        label={`Lecture ${lecture.number}: ${lecture.title}`}
      />
      <section className={styles.transcriptPanel} aria-labelledby="transcript-heading">
        <h2 id="transcript-heading" className={styles.panelHeading}>
          Transcript
        </h2>
        <p className={ui.muted}>Transcript not ready yet</p>
      </section>
    </main>
  );
}
