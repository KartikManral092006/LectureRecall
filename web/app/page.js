import styles from "@/components/landing/Landing.module.css";
import LandingHero from "@/components/landing/LandingHero.js";
import MagneticLink from "@/components/landing/MagneticLink.js";
import Pipeline from "@/components/landing/Pipeline.js";
import { BoundaryIcon, ReviewIcon } from "@/components/landing/PipelineIcons.js";
import ProductTour from "@/components/landing/ProductTour.js";
import QuestionMarquee from "@/components/landing/QuestionMarquee.js";
import SmoothScroll from "@/components/landing/SmoothScroll.js";
import { getCurrentUser } from "@/lib/current-user.js";

function nextStepFor(user) {
  if (user) {
    return { href: "/courses", label: "Open my courses" };
  }
  return { href: "/sign-in", label: "Sign in with Google" };
}

function Promises() {
  return (
    <section className={styles.promises} aria-labelledby="promises-heading">
      <h2 id="promises-heading" className={styles.sectionTitle}>
        Built to be trusted in a classroom
      </h2>
      <div className={styles.promiseGrid}>
        <article className={styles.promise}>
          <span className={styles.promiseIcon}>
            <BoundaryIcon />
          </span>
          <h3 className={styles.promiseTitle}>
            When the lectures don&apos;t cover it, it says so.
          </h3>
          <p className={styles.promiseText}>
            Answers come only from your course&apos;s lectures. If nothing there explains your
            question, you get the closest moments to watch instead of a guess.
          </p>
        </article>
        <article className={styles.promise}>
          <span className={styles.promiseIcon}>
            <ReviewIcon />
          </span>
          <h3 className={styles.promiseTitle}>Teachers decide what students see.</h3>
          <p className={styles.promiseText}>
            Notes and practice quizzes are drafted from each lecture, and reach students only after
            the teacher has read, corrected and approved them.
          </p>
        </article>
      </div>
    </section>
  );
}

export default async function HomePage() {
  const user = await getCurrentUser();
  const nextStep = nextStepFor(user);
  return (
    <main className={styles.landing}>
      <SmoothScroll />
      <LandingHero actionHref={nextStep.href} actionLabel={nextStep.label} />
      <QuestionMarquee />
      <ProductTour />
      <Pipeline />
      <Promises />
      <section className={styles.closing} aria-labelledby="closing-heading">
        <div className={styles.closingInner}>
          <h2 id="closing-heading" className={styles.closingTitle}>
            Your teacher adds you by email.
          </h2>
          <p className={styles.closingText}>
            Sign in with the Google account your teacher used, and your courses will be waiting.
          </p>
          <MagneticLink href={nextStep.href} className={styles.closingAction}>
            {nextStep.label}
          </MagneticLink>
        </div>
      </section>
    </main>
  );
}
