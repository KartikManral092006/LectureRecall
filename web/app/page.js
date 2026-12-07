import AnswerDemo from "@/components/landing/AnswerDemo.js";
import styles from "@/components/landing/Landing.module.css";
import LandingStage from "@/components/landing/LandingStage.js";
import MagneticLink from "@/components/landing/MagneticLink.js";
import { getCurrentUser } from "@/lib/current-user.js";

function nextStepFor(user) {
  if (user) {
    return { href: "/courses", label: "Open my courses" };
  }
  return { href: "/sign-in", label: "Sign in with Google" };
}

export default async function HomePage() {
  const user = await getCurrentUser();
  const nextStep = nextStepFor(user);
  return (
    <main className={styles.landing}>
      <LandingStage actionHref={nextStep.href} actionLabel={nextStep.label} />
      <AnswerDemo />
      <section className={styles.promises} aria-label="What it will and will not do">
        <div className={styles.promise}>
          <h2 className={styles.promiseTitle}>
            When the lectures don&apos;t cover it, it says so.
          </h2>
          <p className={styles.sectionText}>
            Answers come only from your course&apos;s lectures. If nothing there explains your
            question, you get the closest moments to watch instead of a guess.
          </p>
        </div>
        <div className={styles.promise}>
          <h2 className={styles.promiseTitle}>Teachers decide what students see.</h2>
          <p className={styles.sectionText}>
            Notes and practice quizzes are drafted from each lecture, and reach students only after
            the teacher has read, corrected and approved them.
          </p>
        </div>
      </section>
      <section className={styles.closing} aria-labelledby="closing-heading">
        <h2 id="closing-heading" className={styles.closingTitle}>
          Your teacher adds you by email.
        </h2>
        <p className={styles.sectionText}>
          Sign in with the Google account your teacher used, and your courses will be waiting.
        </p>
        <MagneticLink href={nextStep.href} className={styles.primaryAction}>
          {nextStep.label}
        </MagneticLink>
      </section>
    </main>
  );
}
