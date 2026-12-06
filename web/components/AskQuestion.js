"use client";

import { useState } from "react";
import { MAX_QUESTION_LENGTH } from "@/lib/search-options.js";
import AnswerCard from "./AnswerCard.js";
import styles from "./AskQuestion.module.css";
import ui from "./ui.module.css";

const FAILED_MESSAGE = "Asking failed. Please try again.";
const PHASE_MESSAGES = {
  idle: "",
  loading: "Finding the answer in the lectures…",
  done: "The answer is below.",
};

async function askCourse(courseId, question) {
  try {
    const response = await fetch(`/api/courses/${courseId}/answer`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json();
    if (!response.ok) {
      return { phase: "error", answer: null, message: data.error ?? FAILED_MESSAGE };
    }
    return { phase: "done", answer: data, message: "" };
  } catch {
    return { phase: "error", answer: null, message: FAILED_MESSAGE };
  }
}

function QuestionForm({ question, onChange, onSubmit, busy }) {
  return (
    <form className={styles.form} onSubmit={onSubmit}>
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
          onChange={(event) => onChange(event.target.value)}
        />
        <button type="submit" className={ui.button} disabled={busy}>
          Ask
        </button>
      </div>
    </form>
  );
}

export default function AskQuestion({ courseId }) {
  const [question, setQuestion] = useState("");
  const [request, setRequest] = useState({ phase: "idle", answer: null, message: "" });

  async function handleSubmit(event) {
    event.preventDefault();
    setRequest({ phase: "loading", answer: null, message: "" });
    setRequest(await askCourse(courseId, question));
  }

  const isError = request.phase === "error";
  return (
    <section aria-labelledby="ask-heading">
      <h2 id="ask-heading" className={ui.sectionHeading}>
        Ask a question
      </h2>
      <QuestionForm
        question={question}
        onChange={setQuestion}
        onSubmit={handleSubmit}
        busy={request.phase === "loading"}
      />
      <p className={isError ? ui.error : styles.status} role="status">
        {isError ? request.message : PHASE_MESSAGES[request.phase]}
      </p>
      {request.answer && <AnswerCard answer={request.answer} />}
    </section>
  );
}
