import styles from "./Landing.module.css";

const EXAMPLE_QUESTIONS = [
  "semaphore kya hai",
  "What does the dispatcher do?",
  "पेजिंग और सेगमेंटेशन में क्या फ़र्क है?",
  "deadlock kab hota hai",
  "Why does Belady's anomaly happen?",
  "round robin ka time quantum kaise choose karein",
  "थ्रेड और प्रोसेस में अंतर",
  "When is a page fault raised?",
];

export default function QuestionMarquee() {
  return (
    <div className={styles.marquee}>
      <ul className={styles.marqueeTrack} aria-label="Questions students ask">
        {EXAMPLE_QUESTIONS.map((question) => (
          <li key={question} className={styles.marqueeItem}>
            {question}
          </li>
        ))}
        {EXAMPLE_QUESTIONS.map((question) => (
          <li key={`repeat-${question}`} className={styles.marqueeItem} aria-hidden="true">
            {question}
          </li>
        ))}
      </ul>
    </div>
  );
}
