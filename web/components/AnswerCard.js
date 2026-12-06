import Link from "next/link";
import styles from "./AskQuestion.module.css";
import FeedbackButtons from "./FeedbackButtons.js";
import SearchResults from "./SearchResults.js";

function AnswerText({ parts }) {
  return (
    <p className={styles.answerText}>
      {parts.map((part, index) =>
        part.type === "text" ? (
          <span key={index}>{part.text}</span>
        ) : (
          <Link
            key={index}
            href={part.citation.href}
            className={styles.chip}
            title={`Play ${part.citation.lectureTitle} from this moment`}
          >
            {part.citation.label}
          </Link>
        ),
      )}
    </p>
  );
}

export default function AnswerCard({ answer }) {
  const showResults = answer.status !== "answered" && answer.results.length > 0;
  return (
    <div className={styles.answer}>
      {answer.status === "answered" && <AnswerText parts={answer.parts} />}
      {answer.message && (
        <p className={answer.status === "not_covered" ? styles.notCovered : styles.notice}>
          {answer.message}
        </p>
      )}
      {answer.cached && (
        <p className={styles.cachedNote}>This answer was given earlier to the same question.</p>
      )}
      {answer.status !== "search_only" && (
        <FeedbackButtons key={answer.answerId} answerId={answer.answerId} />
      )}
      {showResults && (
        <>
          <h3 className={styles.resultsHeading}>Closest moments in the lectures</h3>
          <SearchResults results={answer.results} />
        </>
      )}
    </div>
  );
}
