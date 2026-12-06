"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { scoreQuiz } from "@/lib/study-items.js";
import styles from "./PracticeQuiz.module.css";
import ui from "./ui.module.css";

function QuestionResult({ question, chosenOption }) {
  const isCorrect = chosenOption === question.correctOption;
  return (
    <div className={isCorrect ? styles.correct : styles.wrong}>
      <p className={styles.verdict}>
        {isCorrect
          ? "Correct."
          : `Not quite. The answer is: ${question.options[question.correctOption]}`}
      </p>
      <p className={styles.explanation}>{question.explanation}</p>
      <Link href={question.momentHref} className={styles.momentLink}>
        Where the lecture explains this: {question.momentLabel}
      </Link>
    </div>
  );
}

function QuizQuestion({ question, number, chosenOption, submitted, onChoose }) {
  return (
    <li className={styles.question}>
      <fieldset className={styles.fieldset} disabled={submitted}>
        <legend className={styles.legend}>
          {number}. {question.question}
        </legend>
        {question.options.map((option, index) => (
          <label key={index} className={styles.option}>
            <input
              type="radio"
              name={`question-${question.id}`}
              checked={chosenOption === index}
              onChange={() => onChoose(question.id, index)}
            />
            <span>{option}</span>
          </label>
        ))}
      </fieldset>
      {submitted && <QuestionResult question={question} chosenOption={chosenOption} />}
    </li>
  );
}

export default function PracticeQuiz({ questions }) {
  const [chosenOptions, setChosenOptions] = useState({});
  const [submitted, setSubmitted] = useState(false);
  const scoreRef = useRef(null);
  const answeredCount = Object.keys(chosenOptions).length;
  const score = scoreQuiz(questions, chosenOptions);

  function choose(questionId, optionIndex) {
    setChosenOptions((current) => ({ ...current, [questionId]: optionIndex }));
  }

  function showScore(event) {
    event.preventDefault();
    setSubmitted(true);
    requestAnimationFrame(() => scoreRef.current?.focus());
  }

  function tryAgain() {
    setChosenOptions({});
    setSubmitted(false);
  }

  return (
    <form onSubmit={showScore}>
      <ol className={styles.questions}>
        {questions.map((question, index) => (
          <QuizQuestion
            key={question.id}
            question={question}
            number={index + 1}
            chosenOption={chosenOptions[question.id]}
            submitted={submitted}
            onChoose={choose}
          />
        ))}
      </ol>
      {submitted ? (
        <div className={styles.result}>
          <p ref={scoreRef} tabIndex={-1} className={styles.score} role="status">
            You got {score.correct} of {score.total} right.
          </p>
          <button type="button" className={ui.secondaryButton} onClick={tryAgain}>
            Try again
          </button>
        </div>
      ) : (
        <div className={styles.result}>
          <button type="submit" className={ui.button} disabled={answeredCount < questions.length}>
            Show my score
          </button>
          <span className={ui.muted}>
            {answeredCount} of {questions.length} answered
          </span>
        </div>
      )}
    </form>
  );
}
