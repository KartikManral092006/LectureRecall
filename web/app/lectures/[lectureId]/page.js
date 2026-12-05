import Link from "next/link";
import LectureViewer from "@/components/LectureViewer.js";
import ui from "@/components/ui.module.css";
import { requireLectureMemberForPage } from "@/lib/course-access.js";
import { getDatabase } from "@/lib/database.js";
import {
  lecturePagePath,
  lectureStatusLabel,
  lectureVideoUrl,
  parseStartSeconds,
  startSecondsWithinLecture,
} from "@/lib/lectures.js";
import { formatDuration } from "@/lib/time.js";
import { listTranscriptSegments } from "@/lib/transcripts.js";
import styles from "./page.module.css";

async function loadTranscript(lecture) {
  if (!lecture.asrModel) {
    return [];
  }
  return listTranscriptSegments(getDatabase(), lecture.id, lecture.asrModel);
}

export default async function LecturePage({ params, searchParams }) {
  const { lectureId } = await params;
  const { t } = await searchParams;
  const requestedStartSeconds = parseStartSeconds(t);
  const returnPath = lecturePagePath(lectureId, requestedStartSeconds);
  const { lecture, membership } = await requireLectureMemberForPage(lectureId, returnPath);
  const startSeconds = startSecondsWithinLecture(requestedStartSeconds, lecture.durationSeconds);
  const segments = await loadTranscript(lecture);
  return (
    <main className={styles.page}>
      <Link href={`/courses/${membership.courseId}`} className={styles.courseLink}>
        {membership.code} · {membership.title}
      </Link>
      <h1 className={ui.title}>{lecture.title}</h1>
      <p className={ui.muted}>
        Lecture {lecture.number} · {formatDuration(lecture.durationSeconds)} ·{" "}
        <span className={ui.badge}>{lectureStatusLabel(lecture.status)}</span>
      </p>
      <LectureViewer
        videoUrl={lectureVideoUrl(lecture.id)}
        startSeconds={startSeconds}
        label={`Lecture ${lecture.number}: ${lecture.title}`}
        asrModel={lecture.asrModel}
        segments={segments}
      />
    </main>
  );
}
