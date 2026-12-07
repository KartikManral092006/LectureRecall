import Link from "next/link";
import LectureViewer from "@/components/LectureViewer.js";
import ui from "@/components/ui.module.css";
import { canReviewNotesAndQuizzes } from "@/lib/access.js";
import { requireLectureMemberForPage } from "@/lib/course-access.js";
import { getDatabase } from "@/lib/database.js";
import {
  lecturePagePath,
  lectureQuizPath,
  lectureReviewPath,
  lectureStatusLabel,
  lectureVideoUrl,
  parseStartSeconds,
  startSecondsWithinLecture,
} from "@/lib/lectures.js";
import {
  APPROVED_ONLY,
  groupNotesByHeading,
  listNotes,
  listQuizQuestions,
} from "@/lib/study-items.js";
import { formatDuration } from "@/lib/time.js";
import { listTranscriptSegments } from "@/lib/transcripts.js";
import styles from "./page.module.css";

async function loadTranscript(lecture) {
  if (!lecture.asrModel) {
    return [];
  }
  return listTranscriptSegments(getDatabase(), lecture.id, lecture.asrModel);
}

function StudyLinks({ lectureId, quizQuestionCount, isTeacher }) {
  if (quizQuestionCount === 0 && !isTeacher) {
    return null;
  }
  return (
    <p className={styles.studyLinks}>
      {quizQuestionCount > 0 && (
        <Link href={lectureQuizPath(lectureId)} className={ui.button}>
          Practice quiz ({quizQuestionCount} questions)
        </Link>
      )}
      {isTeacher && (
        <Link href={lectureReviewPath(lectureId)} className={ui.secondaryButton}>
          Review notes and quiz
        </Link>
      )}
    </p>
  );
}

export const metadata = { title: "Lecture" };

export default async function LecturePage({ params, searchParams }) {
  const { lectureId } = await params;
  const query = await searchParams;
  const requestedStartSeconds = parseStartSeconds(query.t);
  const returnPath = lecturePagePath(lectureId, requestedStartSeconds);
  const { lecture, membership } = await requireLectureMemberForPage(lectureId, returnPath);
  const startSeconds = startSecondsWithinLecture(requestedStartSeconds, lecture.durationSeconds);
  const database = getDatabase();
  const [segments, notes, quizQuestions] = await Promise.all([
    loadTranscript(lecture),
    listNotes(database, lecture.id, APPROVED_ONLY),
    listQuizQuestions(database, lecture.id, APPROVED_ONLY),
  ]);
  return (
    <main className={styles.page}>
      <Link href={`/courses/${membership.courseId}`} className={styles.courseLink}>
        {membership.title} ({membership.code})
      </Link>
      <h1 className={ui.title}>{lecture.title}</h1>
      <p className={ui.cardMeta}>
        <span>
          Lecture {lecture.number}, {formatDuration(lecture.durationSeconds)} long
        </span>
        <span className={ui.badge}>{lectureStatusLabel(lecture.status)}</span>
      </p>
      <StudyLinks
        lectureId={lecture.id}
        quizQuestionCount={quizQuestions.length}
        isTeacher={canReviewNotesAndQuizzes(membership)}
      />
      <LectureViewer
        videoUrl={lectureVideoUrl(lecture.id)}
        startSeconds={startSeconds}
        label={`Lecture ${lecture.number}: ${lecture.title}`}
        asrModel={lecture.asrModel}
        segments={segments}
        noteGroups={groupNotesByHeading(notes)}
      />
    </main>
  );
}
