import styles from "./Tour.module.css";

const TRANSCRIPT = [
  { time: "14:05", text: "Pehle critical section ki problem dekhte hain." },
  { time: "14:19", text: "Do process ek hi variable ko update kar rahe hain." },
  {
    time: "14:32",
    text: "Semaphore ek counter hai, jis par process wait aur signal karte hain.",
    cited: true,
  },
  { time: "14:48", text: "Agar value zero hai, toh process wahin ruk jaata hai." },
  { time: "15:03", text: "Signal milte hi agla process aage badhta hai." },
];

function AskScreen() {
  return (
    <div className={styles.screen} data-tour="ask-screen">
      <p className={styles.mockHeading}>
        <span className={styles.mockCode}>CS-OS-2026</span> Operating Systems
      </p>
      <p className={styles.mockLabel}>Ask a question</p>
      <div className={styles.mockInput}>
        <span className={styles.mockTyped} data-tour="typed">
          semaphore kya hai
        </span>
        <span className={styles.mockAsk}>Ask</span>
      </div>
      <div className={styles.mockAnswer} data-tour="answer">
        <p className={styles.mockAnswerText}>
          A semaphore is a counter that processes wait on and signal{" "}
          <span className={styles.mockChip} data-tour="chip">
            1
          </span>
          . When it reaches zero, the next process waits until another one signals{" "}
          <span className={styles.mockChip}>2</span>.
        </p>
        <ul className={styles.mockSources}>
          <li>
            <span className={styles.mockTime}>14:32</span> Lecture 12: Process synchronisation
          </li>
          <li>
            <span className={styles.mockTime}>16:05</span> Lecture 12: Process synchronisation
          </li>
        </ul>
      </div>
    </div>
  );
}

function WatchScreen() {
  return (
    <div className={styles.screen} data-tour="watch-screen">
      <p className={styles.mockHeading}>Lecture 12: Process synchronisation</p>
      <div className={styles.mockPlayer}>
        <div className={styles.mockSlide}>
          <p className={styles.slideTitle}>Semaphores</p>
          <p className={styles.slideLine}>wait(S): while S ≤ 0, sleep; then S = S − 1</p>
          <p className={styles.slideLine}>signal(S): S = S + 1, wake one waiting process</p>
        </div>
        <div className={styles.mockControls}>
          <span className={styles.mockPlay} />
          <span className={styles.mockClock}>
            <span data-tour="clock">14:32</span> / 52:10
          </span>
          <span className={styles.mockTrack}>
            <span className={styles.mockPlayed} data-tour="played" />
            <span className={styles.mockKnob} data-tour="knob" />
          </span>
        </div>
      </div>
      <ol className={styles.mockTranscript}>
        {TRANSCRIPT.map((line) => (
          <li
            key={line.time}
            className={line.cited ? styles.mockLineCited : styles.mockLine}
            data-tour={line.cited ? "highlight" : undefined}
          >
            <span className={styles.mockLineTime}>{line.time}</span>
            <span>{line.text}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function ProductMockup() {
  return (
    <div className={styles.browser} aria-hidden="true">
      <div className={styles.browserBar}>
        <span className={styles.browserDots}>
          <span />
          <span />
          <span />
        </span>
        <span className={styles.browserAddress}>LectureRecall</span>
      </div>
      <div className={styles.screens} data-tour="screens">
        <AskScreen />
        <WatchScreen />
        <svg
          className={styles.cursor}
          data-tour="cursor"
          viewBox="0 0 24 24"
          width="28"
          height="28"
        >
          <path d="M5 3l14 8.5-6.2 1.3 3.6 6.9-2.6 1.3-3.6-6.9L5 18.5z" />
        </svg>
      </div>
    </div>
  );
}
