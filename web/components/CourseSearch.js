"use client";

import Link from "next/link";
import { useState } from "react";
import {
  DEFAULT_SEARCH_MODE,
  MAX_QUESTION_LENGTH,
  SEARCH_MODES,
  SEARCH_MODE_LABELS,
} from "@/lib/search-options.js";
import { formatDuration } from "@/lib/time.js";
import styles from "./CourseSearch.module.css";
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
      return { status: "error", results: [], message: data.error ?? FAILED_MESSAGE };
    }
    return { status: "done", results: data.results, message: "" };
  } catch {
    return { status: "error", results: [], message: FAILED_MESSAGE };
  }
}

function statusText(state) {
  if (state.status === "loading") {
    return "Searching…";
  }
  if (state.status === "error") {
    return state.message;
  }
  if (state.status === "done" && state.results.length === 0) {
    return "No moment in this course matches. Try other words or another mode.";
  }
  if (state.status === "done") {
    return `${state.results.length} moments found.`;
  }
  return "";
}

function SearchResults({ results }) {
  return (
    <ol className={styles.results}>
      {results.map((result) => {
        const time = formatDuration(result.startSeconds);
        return (
          <li key={result.chunkId} className={styles.result}>
            <p className={styles.resultHeading}>
              <Link
                href={result.href}
                className={styles.time}
                aria-label={`Play lecture ${result.lectureNumber} from ${time}`}
              >
                {time}
              </Link>
              <span className={styles.lecture}>
                Lecture {result.lectureNumber}: {result.lectureTitle}
              </span>
            </p>
            <p className={styles.preview}>{result.preview}</p>
          </li>
        );
      })}
    </ol>
  );
}

export default function CourseSearch({ courseId }) {
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState(DEFAULT_SEARCH_MODE);
  const [state, setState] = useState({ status: "idle", results: [], message: "" });

  async function handleSubmit(event) {
    event.preventDefault();
    setState({ status: "loading", results: [], message: "" });
    setState(await searchCourse(courseId, question, mode));
  }

  return (
    <section aria-labelledby="search-heading">
      <h2 id="search-heading" className={ui.sectionHeading}>
        Search lectures
      </h2>
      <form className={styles.form} onSubmit={handleSubmit} role="search">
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
          onChange={(event) => setQuestion(event.target.value)}
        />
        <div className={styles.controls}>
          <label className={styles.modeLabel} htmlFor="search-mode">
            Mode
            <select
              id="search-mode"
              className={styles.select}
              value={mode}
              onChange={(event) => setMode(event.target.value)}
            >
              {SEARCH_MODES.map((value) => (
                <option key={value} value={value}>
                  {SEARCH_MODE_LABELS[value]}
                </option>
              ))}
            </select>
          </label>
          <button type="submit" className={ui.button} disabled={state.status === "loading"}>
            Search
          </button>
        </div>
      </form>
      <p className={state.status === "error" ? ui.error : styles.status} role="status">
        {statusText(state)}
      </p>
      {state.results.length > 0 && <SearchResults results={state.results} />}
    </section>
  );
}
