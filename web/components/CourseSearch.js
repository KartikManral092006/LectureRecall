"use client";

import { useState } from "react";
import {
  DEFAULT_SEARCH_MODE,
  MAX_QUESTION_LENGTH,
  SEARCH_MODES,
  SEARCH_MODE_LABELS,
} from "@/lib/search-options.js";
import styles from "./CourseSearch.module.css";
import SearchResults from "./SearchResults.js";
import ui from "./ui.module.css";

const FAILED_MESSAGE = "Search failed. Please try again.";

async function searchCourse(courseId, question, mode) {
  try {
    const response = await fetch(`/api/courses/${courseId}/search`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ question, mode }),
    });
    const data = await response.json();
    if (!response.ok) {
      return { phase: "error", results: [], message: data.error ?? FAILED_MESSAGE };
    }
    return { phase: "done", results: data.results, message: "" };
  } catch {
    return { phase: "error", results: [], message: FAILED_MESSAGE };
  }
}

function statusText(request) {
  if (request.phase === "loading") {
    return "Searching…";
  }
  if (request.phase === "error") {
    return request.message;
  }
  if (request.phase === "done" && request.results.length === 0) {
    return "No moment in this course matches. Try other words or another mode.";
  }
  if (request.phase === "done") {
    return `${request.results.length} moments found.`;
  }
  return "";
}

function ModeSelect({ mode, onChange }) {
  return (
    <label className={styles.modeLabel} htmlFor="search-mode">
      Mode
      <select
        id="search-mode"
        className={styles.select}
        value={mode}
        onChange={(event) => onChange(event.target.value)}
      >
        {SEARCH_MODES.map((value) => (
          <option key={value} value={value}>
            {SEARCH_MODE_LABELS[value]}
          </option>
        ))}
      </select>
    </label>
  );
}

function SearchForm({ question, mode, onQuestionChange, onModeChange, onSubmit, busy }) {
  return (
    <form className={styles.form} onSubmit={onSubmit} role="search">
      <label className={styles.label} htmlFor="search-question">
        Question or words, in English, Hindi or Hinglish
      </label>
      <input
        id="search-question"
        className={styles.input}
        type="search"
        value={question}
        maxLength={MAX_QUESTION_LENGTH}
        required
        onChange={(event) => onQuestionChange(event.target.value)}
      />
      <div className={styles.controls}>
        <ModeSelect mode={mode} onChange={onModeChange} />
        <button type="submit" className={ui.button} disabled={busy}>
          Search
        </button>
      </div>
    </form>
  );
}

export default function CourseSearch({ courseId }) {
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState(DEFAULT_SEARCH_MODE);
  const [request, setRequest] = useState({ phase: "idle", results: [], message: "" });

  async function handleSubmit(event) {
    event.preventDefault();
    setRequest({ phase: "loading", results: [], message: "" });
    setRequest(await searchCourse(courseId, question, mode));
  }

  return (
    <section aria-labelledby="search-heading">
      <h2 id="search-heading" className={ui.sectionHeading}>
        Search lectures
      </h2>
      <SearchForm
        question={question}
        mode={mode}
        onQuestionChange={setQuestion}
        onModeChange={setMode}
        onSubmit={handleSubmit}
        busy={request.phase === "loading"}
      />
      <p className={request.phase === "error" ? ui.error : styles.status} role="status">
        {statusText(request)}
      </p>
      {request.results.length > 0 && <SearchResults results={request.results} />}
    </section>
  );
}
