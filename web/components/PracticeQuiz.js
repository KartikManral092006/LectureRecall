"use client";

import Link from "next/link";
import { useState } from "react";
import { scoreQuiz } from "@/lib/study-items.js";
import styles from "./PracticeQuiz.module.css";
import ui from "./ui.module.css";
import useFocusTarget from "./useFocusTarget.js";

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

function QuizQuestion({ question, number, chosenOption, submitted, firstOptionRef, onChoose }) {
  return (
    <li className={styles.question}>
      <fieldset className={styles.fieldset} disabled={submitted}>
        <legend className={styles.legend}>
          {number}. {question.question}
        </legend>
        {question.options.map((option, index) => (
          <label key={index} className={styles.option}>
            <input
              ref={index === 0 ? firstOptionRef : undefined}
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

function QuizScore({ score, scoreRef, onTryAgain }) {
  return (
    <div className={styles.result}>
      <p ref={scoreRef} tabIndex={-1} className={styles.score} role="status">
        You got {score.correct} of {score.total} right.
      </p>
      <button type="button" className={ui.secondaryButton} onClick={onTryAgain}>
        Try again
      </button>
    </div>
  );
}

function ShowScoreButton({ answeredCount, questionCount }) {
  return (
    <div className={styles.result}>
      <button type="submit" className={ui.button} disabled={answeredCount < questionCount}>
        Show my score
      </button>
      <span className={ui.muted}>
        {answeredCount} of {questionCount} answered
      </span>
    </div>
  );
}

export default function PracticeQuiz({ questions }) {
  const [chosenOptions, setChosenOptions] = useState({});
  const [submitted, setSubmitted] = useState(false);
  const [scoreRef, focusScore] = useFocusTarget();
  const [firstOptionRef, focusFirstOption] = useFocusTarget();
  const answeredCount = Object.keys(chosenOptions).length;
  const score = scoreQuiz(questions, chosenOptions);

  function choose(questionId, optionIndex) {
    setChosenOptions((current) => ({ ...current, [questionId]: optionIndex }));
  }

  function showScore(event) {
    event.preventDefault();
    setSubmitted(true);
    focusScore();
  }

  function tryAgain() {
    setChosenOptions({});
    setSubmitted(false);
    focusFirstOption();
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
            firstOptionRef={index === 0 ? firstOptionRef : undefined}
            onChoose={choose}
          />
        ))}
      </ol>
      {submitted ? (
        <QuizScore score={score} scoreRef={scoreRef} onTryAgain={tryAgain} />
      ) : (
        <ShowScoreButton answeredCount={answeredCount} questionCount={questions.length} />
      )}
    </form>
  );
}
