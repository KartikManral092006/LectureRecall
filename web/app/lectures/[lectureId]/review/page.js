import Link from "next/link";
import { forbidden } from "next/navigation";
import GenerateStudyItems from "@/components/GenerateStudyItems.js";
import NoteReview from "@/components/NoteReview.js";
import QuizQuestionReview from "@/components/QuizQuestionReview.js";
import styles from "@/components/StudyReview.module.css";
import ui from "@/components/ui.module.css";
import { canReviewNotesAndQuizzes } from "@/lib/access.js";
import { citationLabel } from "@/lib/answers.js";
import { requireLectureMemberForPage } from "@/lib/course-access.js";
import { getDatabase } from "@/lib/database.js";
import {
  GENERATION_JOB_KINDS,
  GENERATION_JOB_LABELS,
  describeGenerationJob,
  listGenerationJobs,
} from "@/lib/generation.js";
import { lecturePagePath, lectureReviewPath } from "@/lib/lectures.js";
import {
  DRAFTS_AND_APPROVED,
  countApproved,
  countEdited,
  listNotes,
  listQuizQuestions,
} from "@/lib/study-items.js";

function withMoment(item, lecture) {
  return {
    ...item,
    momentHref: lecturePagePath(lecture.id, item.startSeconds),
    momentLabel: citationLabel(lecture.number, item.startSeconds),
  };
}

function GenerationJobs({ jobs }) {
  return (
    <ul className={styles.jobs}>
      {GENERATION_JOB_KINDS.map((kind) => {
        const job = jobs.find((candidate) => candidate.kind === kind) ?? null;
        return (
          <li key={kind}>
            <strong>{GENERATION_JOB_LABELS[kind]}:</strong> {describeGenerationJob(job)}
            {job?.lastError && job.status !== "done" && (
              <span className={styles.jobError}>{job.lastError}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function ReviewSummary({ label, items }) {
  return (
    <p className={styles.summary}>
      {label}: {items.length} in total, {countApproved(items)} approved, {countEdited(items)} edited
      by a teacher.
    </p>
  );
}

export default async function ReviewPage({ params }) {
  const { lectureId } = await params;
  const { lecture, membership } = await requireLectureMemberForPage(
    lectureId,
    lectureReviewPath(lectureId),
  );
  if (!canReviewNotesAndQuizzes(membership)) {
    forbidden();
  }
  const database = getDatabase();
  const [notes, questions, jobs] = await Promise.all([
    listNotes(database, lecture.id, DRAFTS_AND_APPROVED),
    listQuizQuestions(database, lecture.id, DRAFTS_AND_APPROVED),
    listGenerationJobs(database, lecture.id),
  ]);
  return (
    <main className={ui.page}>
      <Link href={lecturePagePath(lecture.id)}>
        Lecture {lecture.number}: {lecture.title}
      </Link>
      <h1 className={ui.title}>Review notes and quiz</h1>
      <p className={ui.muted}>Students see only approved items.</p>
      <GenerateStudyItems lectureId={lecture.id} isSearchable={lecture.status === "indexed"} />
      <GenerationJobs jobs={jobs} />
      <h2 className={ui.sectionHeading}>Notes</h2>
      <ReviewSummary label="Notes" items={notes} />
      <ul className={styles.items}>
        {notes.map((note) => (
          <NoteReview key={note.id} note={withMoment(note, lecture)} />
        ))}
      </ul>
      <h2 className={ui.sectionHeading}>Quiz questions</h2>
      <ReviewSummary label="Quiz questions" items={questions} />
      <ul className={styles.items}>
        {questions.map((question) => (
          <QuizQuestionReview key={question.id} question={withMoment(question, lecture)} />
        ))}
      </ul>
    </main>
  );
}
