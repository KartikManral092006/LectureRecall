"use client";

import Link from "next/link";
import { useState } from "react";
import { MAX_QUESTION_LENGTH } from "@/lib/search-options.js";
import styles from "./AskQuestion.module.css";
import SearchResults from "./SearchResults.js";
import ui from "./ui.module.css";

const FAILED_MESSAGE = "Asking failed. Please try again.";
const FEEDBACK_FAILED_MESSAGE = "Your rating was not saved. Please try again.";

async function askCourse(courseId, question) {
  try {
    const response = await fetch(`/api/courses/${courseId}/answer`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json();
    if (!response.ok) {
      return { status: "error", answer: null, message: data.error ?? FAILED_MESSAGE };
    }
    return { status: "done", answer: data, message: "" };
  } catch {
    return { status: "error", answer: null, message: FAILED_MESSAGE };
  }
}

async function sendFeedback(answerId, rating) {
  try {
    const response = await fetch(`/api/answers/${answerId}/feedback`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ rating }),
    });
    return response.ok;
  } catch {
    return false;
  }
}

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

function FeedbackButtons({ answerId }) {
  const [rating, setRating] = useState(null);
  const [failed, setFailed] = useState(false);

  async function rate(value) {
    setRating(value);
    setFailed(!(await sendFeedback(answerId, value)));
  }

  return (
    <div className={styles.feedback} role="group" aria-label="Rate this answer">
      <span className={styles.feedbackQuestion}>Was this helpful?</span>
      <button
        type="button"
        className={styles.feedbackButton}
        aria-label="Helpful"
        aria-pressed={rating === 1}
        onClick={() => rate(1)}
      >
        👍
      </button>
      <button
        type="button"
        className={styles.feedbackButton}
        aria-label="Not helpful"
        aria-pressed={rating === -1}
        onClick={() => rate(-1)}
      >
        👎
      </button>
      {failed && <span className={ui.error}>{FEEDBACK_FAILED_MESSAGE}</span>}
    </div>
  );
}

function Answer({ answer }) {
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

export default function AskQuestion({ courseId }) {
  const [question, setQuestion] = useState("");
  const [state, setState] = useState({ status: "idle", answer: null, message: "" });

  async function handleSubmit(event) {
    event.preventDefault();
    setState({ status: "loading", answer: null, message: "" });
    setState(await askCourse(courseId, question));
  }

  return (
    <section aria-labelledby="ask-heading">
      <h2 id="ask-heading" className={ui.sectionHeading}>
        Ask a question
      </h2>
      <form className={styles.form} onSubmit={handleSubmit}>
        <label className={styles.label} htmlFor="ask-question">
          Your question, in English, Hindi or Hinglish
        </label>
        <div className={styles.row}>
          <input
            id="ask-question"
            className={styles.input}
            type="text"
            value={question}
            maxLength={MAX_QUESTION_LENGTH}
            required
            onChange={(event) => setQuestion(event.target.value)}
          />
          <button type="submit" className={ui.button} disabled={state.status === "loading"}>
            Ask
          </button>
        </div>
      </form>
      <p className={state.status === "error" ? ui.error : styles.status} role="status">
        {state.status === "loading" && "Finding the answer in the lectures…"}
        {state.status === "error" && state.message}
      </p>
      {state.answer && <Answer answer={state.answer} />}
    </section>
  );
}
