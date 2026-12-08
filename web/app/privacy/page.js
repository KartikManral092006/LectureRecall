import ui from "@/components/ui.module.css";
import { readPrivacyContactEmail } from "@/lib/settings.js";
import styles from "./page.module.css";

export const metadata = { title: "Privacy" };

function WhatIsStored() {
  return (
    <section className={styles.section} aria-labelledby="stored-heading">
      <h2 id="stored-heading">What is stored</h2>
      <ul>
        <li>
          From your Google sign-in: your name, email address and profile picture link. Google tells
          LectureRecall who you are; we never see your Google password.
        </li>
        <li>
          For each browser you sign in with: when you signed in, its network (IP) address and the
          browser&apos;s name. A sign-in lasts 7 days and is extended while you keep using it.
        </li>
        <li>Which courses you belong to, and whether you are a student or a teacher.</li>
        <li>For teachers: which lectures you uploaded.</li>
        <li>
          Each question you ask, the answer, the lecture moments it cited, when you asked, how long
          the answer took and what it cost. Questions are linked to your account so the daily
          question limit works and so you can rate your own answers.
        </li>
        <li>Your thumbs up or thumbs down on an answer.</li>
        <li>Searches are not saved.</li>
      </ul>
    </section>
  );
}

function WhoCanSeeIt() {
  return (
    <section className={styles.section} aria-labelledby="who-heading">
      <h2 id="who-heading">Who can see it</h2>
      <ul>
        <li>
          Lecture videos, transcripts, notes and quizzes: only members of that course. Draft notes
          and quiz questions: only the course&apos;s teachers, until they approve them.
        </li>
        <li>
          Your questions and answers: no other student and no teacher can see them in LectureRecall.
        </li>
        <li>
          The person who runs LectureRecall can read the database, including which account asked
          which question. They use it only to keep the service working and to measure it.
        </li>
        <li>
          To write an answer, LectureRecall sends your question and the matching lecture excerpts to
          its AI provider (currently Groq). Your name and email are never sent.
        </li>
      </ul>
    </section>
  );
}

function Evaluation() {
  return (
    <section className={styles.section} aria-labelledby="evaluation-heading">
      <h2 id="evaluation-heading">How questions are used to measure LectureRecall</h2>
      <p>
        To check how well LectureRecall works, the person running it counts how many questions are
        asked, how many get an answer, how many answers get a thumbs up, and how long and how much
        they take. These reports contain no names, emails or account numbers. When questions are
        read or quoted to study mistakes, they are copied without your name or email.
      </p>
    </section>
  );
}

function Deletion({ contactEmail }) {
  return (
    <section className={styles.section} aria-labelledby="deletion-heading">
      <h2 id="deletion-heading">How to ask for deletion</h2>
      <p>
        {contactEmail ? (
          <>
            Email <a href={`mailto:${contactEmail}`}>{contactEmail}</a>, or ask your course teacher,
          </>
        ) : (
          "Ask your course teacher, who will pass it on to the person running LectureRecall,"
        )}{" "}
        from the email address you sign in with.
      </p>
      <ul>
        <li>
          We delete your name, email, Google link, sign-ins, course memberships and ratings. You
          lose access to your courses.
        </li>
        <li>
          Your questions stay, with no link to you, unless you ask for them to be deleted too. Say
          so in the same request: once your account is gone, nobody can tell which questions were
          yours.
        </li>
        <li>If you sign in again later, you get a new account with no courses.</li>
      </ul>
    </section>
  );
}

export default function PrivacyPage() {
  return (
    <main className={ui.page}>
      <h1 className={ui.title}>Privacy</h1>
      <p className={ui.muted}>
        LectureRecall is a student project, piloted with one class. This page says in plain words
        what it keeps about you.
      </p>
      <WhatIsStored />
      <WhoCanSeeIt />
      <Evaluation />
      <Deletion contactEmail={readPrivacyContactEmail()} />
    </main>
  );
}
