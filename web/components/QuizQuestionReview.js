"use client";

import { useEffect, useRef, useState } from "react";
import ReviewActions from "./ReviewActions.js";
import ReviewFormButtons from "./ReviewFormButtons.js";
import ReviewItemHeader from "./ReviewItemHeader.js";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";
import useFocusTarget from "./useFocusTarget.js";
import useJsonAction from "./useJsonAction.js";

const SAVE_FAILED_MESSAGE = "The change was not saved. Please try again.";

function OptionFields({ questionId, options, correctOption, onChangeOption, onChooseCorrect }) {
  return (
    <fieldset className={styles.optionFields}>
      <legend>Options (mark the correct one)</legend>
      {options.map((option, index) => (
        <div key={index} className={styles.optionRow}>
          <label className={styles.correctChoice}>
            <input
              type="radio"
              name={`correct-${questionId}`}
              checked={correctOption === index}
              onChange={() => onChooseCorrect(index)}
            />
            <span className={styles.visuallyHidden}>Option {index + 1} is</span> correct
          </label>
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
  const questionRef = useRef(null);

  useEffect(() => {
    questionRef.current.focus();
  }, []);

  function changeOption(changedIndex, value) {
    setOptions(options.map((option, index) => (index === changedIndex ? value : option)));
  }

  function submit(event) {
    event.preventDefault();
    if (!busy) {
      onSave({ question: text, options, correctOption, explanation });
    }
  }

  return (
    <form className={styles.editForm} onSubmit={submit}>
      <label className={styles.field}>
        Question
        <textarea
          ref={questionRef}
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
      <ReviewFormButtons busy={busy} onCancel={onCancel} />
    </form>
  );
}

function QuizQuestionText({ question }) {
  return (
    <>
      <p className={styles.itemText}>{question.question}</p>
      <ol className={styles.options}>
        {question.options.map((option, index) => {
          const isCorrect = index === question.correctOption;
          return (
            <li key={index} className={isCorrect ? styles.correctOption : undefined}>
              {option}
              {isCorrect && " (correct)"}
            </li>
          );
        })}
      </ol>
      <p className={styles.explanation}>{question.explanation}</p>
    </>
  );
}

export default function QuizQuestionReview({ question, listHeadingId }) {
  const [editing, setEditing] = useState(false);
  const { busy, error, run } = useJsonAction(SAVE_FAILED_MESSAGE);
  const [editButtonRef, focusEditButton] = useFocusTarget();
  const url = `/api/quiz-questions/${question.id}`;

  function stopEditing() {
    setEditing(false);
    focusEditButton();
  }

  async function save(fields) {
    if (await run(url, "PATCH", fields)) {
      stopEditing();
    }
  }

  async function remove() {
    if (await run(url, "DELETE")) {
      document.getElementById(listHeadingId)?.focus();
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
          onCancel={stopEditing}
        />
      ) : (
        <>
          <QuizQuestionText question={question} />
          <ReviewActions
            itemId={`question-${question.id}`}
            status={question.status}
            busy={busy}
            editButtonRef={editButtonRef}
            onSetStatus={(status) => run(url, "PATCH", { status })}
            onEdit={() => setEditing(true)}
            onDelete={remove}
          />
        </>
      )}
      {error && (
        <p role="alert" className={ui.error}>
          {error}
        </p>
      )}
    </li>
  );
}
