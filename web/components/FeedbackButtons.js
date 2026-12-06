"use client";

import { useState } from "react";
import styles from "./AskQuestion.module.css";
import ui from "./ui.module.css";

const FEEDBACK_FAILED_MESSAGE = "Your rating was not saved. Please try again.";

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

function RatingButton({ label, emoji, pressed, onPress }) {
  return (
    <button
      type="button"
      className={styles.feedbackButton}
      aria-label={label}
      aria-pressed={pressed}
      onClick={onPress}
    >
      {emoji}
    </button>
  );
}

export default function FeedbackButtons({ answerId }) {
  const [rating, setRating] = useState(null);
  const [failed, setFailed] = useState(false);

  async function rate(value) {
    const previousRating = rating;
    setRating(value);
    const saved = await sendFeedback(answerId, value);
    if (!saved) {
      setRating(previousRating);
    }
    setFailed(!saved);
  }

  return (
    <div className={styles.feedback} role="group" aria-label="Rate this answer">
      <span className={styles.feedbackQuestion}>Was this helpful?</span>
      <RatingButton label="Helpful" emoji="👍" pressed={rating === 1} onPress={() => rate(1)} />
      <RatingButton
        label="Not helpful"
        emoji="👎"
        pressed={rating === -1}
        onPress={() => rate(-1)}
      />
      {failed && (
        <span role="alert" className={ui.error}>
          {FEEDBACK_FAILED_MESSAGE}
        </span>
      )}
    </div>
  );
}
