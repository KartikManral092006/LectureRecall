"use client";

import { useState } from "react";
import ReviewActions from "./ReviewActions.js";
import ReviewItemHeader from "./ReviewItemHeader.js";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";
import useReviewAction from "./useReviewAction.js";

function OptionFields({ questionId, options, correctOption, onChangeOption, onChooseCorrect }) {
  return (
    <fieldset className={styles.optionFields}>
      <legend>Options (choose the correct one)</legend>
      {options.map((option, index) => (
        <div key={index} className={styles.optionRow}>
          <input
            type="radio"
            name={`correct-${questionId}`}
            aria-label={`Option ${index + 1} is correct`}
            checked={correctOption === index}
            onChange={() => onChooseCorrect(index)}
          />
          <input
            className={styles.input}
            aria-label={`Option ${index + 1}`}
            value={option}
            required
            onChange={(event) => onChangeOption(index, event.target.value)}
          />
        </div>
      ))}
    </fieldset>
  );
}

function QuizQuestionEditForm({ question, busy, onSave, onCancel }) {
  const [text, setText] = useState(question.question);
  const [options, setOptions] = useState(question.options);
  const [correctOption, setCorrectOption] = useState(question.correctOption);
  const [explanation, setExplanation] = useState(question.explanation);

  function changeOption(changedIndex, value) {
    setOptions(options.map((option, index) => (index === changedIndex ? value : option)));
  }

  function submit(event) {
    event.preventDefault();
    onSave({ question: text, options, correctOption, explanation });
  }

  return (
    <form className={styles.editForm} onSubmit={submit}>
      <label className={styles.field}>
        Question
        <textarea
          className={styles.textarea}
          value={text}
          required
          rows={2}
          onChange={(event) => setText(event.target.value)}
        />
      </label>
      <OptionFields
        questionId={question.id}
        options={options}
        correctOption={correctOption}
        onChangeOption={changeOption}
        onChooseCorrect={setCorrectOption}
      />
      <label className={styles.field}>
        Explanation (one line)
        <input
          className={styles.input}
          value={explanation}
          required
          onChange={(event) => setExplanation(event.target.value)}
        />
      </label>
      <div className={styles.actions}>
        <button type="submit" className={ui.button} disabled={busy}>
          Save
        </button>
        <button type="button" className={ui.secondaryButton} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function QuizQuestionText({ question }) {
  return (
    <>
      <p className={styles.itemText}>{question.question}</p>
      <ol className={styles.options}>
        {question.options.map((option, index) => (
          <li
            key={index}
            className={index === question.correctOption ? styles.correctOption : undefined}
          >
            {option}
            {index === question.correctOption && " (correct)"}
          </li>
        ))}
      </ol>
      <p className={styles.explanation}>{question.explanation}</p>
    </>
  );
}

export default function QuizQuestionReview({ question }) {
  const [editing, setEditing] = useState(false);
  const { busy, error, run } = useReviewAction();
  const url = `/api/quiz-questions/${question.id}`;

  async function save(fields) {
    if (await run(url, "PATCH", fields)) {
      setEditing(false);
    }
  }

  return (
    <li className={styles.item}>
      <ReviewItemHeader
        status={question.status}
        edited={question.edited}
        momentHref={question.momentHref}
        momentLabel={question.momentLabel}
      />
      {editing ? (
        <QuizQuestionEditForm
          question={question}
          busy={busy}
          onSave={save}
          onCancel={() => setEditing(false)}
        />
      ) : (
        <>
          <QuizQuestionText question={question} />
          <ReviewActions
            status={question.status}
            busy={busy}
            onSetStatus={(status) => run(url, "PATCH", { status })}
            onEdit={() => setEditing(true)}
            onDelete={() => run(url, "DELETE")}
          />
        </>
      )}
      {error && <p className={ui.error}>{error}</p>}
    </li>
  );
}
