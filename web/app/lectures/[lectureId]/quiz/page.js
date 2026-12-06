import Link from "next/link";
import PracticeQuiz from "@/components/PracticeQuiz.js";
import ui from "@/components/ui.module.css";
import { citationLabel } from "@/lib/answers.js";
import { requireLectureMemberForPage } from "@/lib/course-access.js";
import { getDatabase } from "@/lib/database.js";
import { lecturePagePath, lectureQuizPath } from "@/lib/lectures.js";
import { APPROVED_ONLY, listQuizQuestions } from "@/lib/study-items.js";

function practiceQuestion(question, lecture) {
  return {
    id: question.id,
    question: question.question,
    options: question.options,
    correctOption: question.correctOption,
    explanation: question.explanation,
    momentHref: lecturePagePath(lecture.id, question.startSeconds),
    momentLabel: citationLabel(lecture.number, question.startSeconds),
  };
}

export const metadata = { title: "Practice quiz" };

export default async function QuizPage({ params }) {
  const { lectureId } = await params;
  const { lecture } = await requireLectureMemberForPage(lectureId, lectureQuizPath(lectureId));
  const questions = await listQuizQuestions(getDatabase(), lecture.id, APPROVED_ONLY);
  return (
    <main className={ui.page}>
      <Link href={lecturePagePath(lecture.id)} className={ui.tapLink}>
        Lecture {lecture.number}: {lecture.title}
      </Link>
      <h1 className={ui.title}>Practice quiz</h1>
      {questions.length === 0 ? (
        <p className={ui.muted}>This lecture has no approved quiz questions yet.</p>
      ) : (
        <PracticeQuiz
          questions={questions.map((question) => practiceQuestion(question, lecture))}
        />
      )}
    </main>
  );
}
