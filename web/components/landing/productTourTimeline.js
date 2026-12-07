import { gsap } from "gsap";
import { formatDuration } from "@/lib/time.js";

export const QUESTION_LENGTH = "semaphore kya hai".length;
export const CITED_SECONDS = 14 * 60 + 32;
export const LECTURE_SECONDS = 52 * 60 + 10;
export const PLAYED_SHARE = `${((CITED_SECONDS / LECTURE_SECONDS) * 100).toFixed(2)}%`;

function tourParts(root) {
  const find = (name) => root.querySelector(`[data-tour="${name}"]`);
  return {
    screens: find("screens"),
    typed: find("typed"),
    answer: find("answer"),
    chip: find("chip"),
    askScreen: find("ask-screen"),
    watchScreen: find("watch-screen"),
    cursor: find("cursor"),
    played: find("played"),
    knob: find("knob"),
    clock: find("clock"),
    highlight: find("highlight"),
  };
}

function chipCenter(parts) {
  const screensBox = parts.screens.getBoundingClientRect();
  const chipBox = parts.chip.getBoundingClientRect();
  return {
    x: chipBox.left - screensBox.left + chipBox.width / 2,
    y: chipBox.top - screensBox.top + chipBox.height / 2,
  };
}

function stepAt(timeline) {
  const time = timeline.time();
  if (time >= timeline.labels.watch) {
    return "2";
  }
  return time >= timeline.labels.answer ? "1" : "0";
}

function addQuestion(timeline, parts) {
  timeline
    .fromTo(
      parts.typed,
      { clipPath: "inset(0 100% 0 0)" },
      { clipPath: "inset(0 0% 0 0)", duration: 1.4, ease: `steps(${QUESTION_LENGTH})` },
    )
    .addLabel("answer", "+=0.3")
    .from(parts.answer, { autoAlpha: 0, y: 16, duration: 0.6 }, "answer");
}

function addClick(timeline, parts) {
  timeline
    .fromTo(
      parts.cursor,
      {
        autoAlpha: 0,
        x: () => parts.screens.clientWidth * 0.85,
        y: () => parts.screens.clientHeight * 0.9,
      },
      {
        autoAlpha: 1,
        x: () => chipCenter(parts).x,
        y: () => chipCenter(parts).y,
        duration: 1,
        ease: "power3.inOut",
      },
      "+=0.4",
    )
    .to(parts.chip, { scale: 0.85, duration: 0.12, yoyo: true, repeat: 1 });
}

function addPlayback(timeline, parts) {
  const playback = { seconds: 0 };
  timeline
    .addLabel("watch", "+=0.2")
    .to(parts.askScreen, { autoAlpha: 0, xPercent: -6, duration: 0.6 }, "watch")
    .to(parts.cursor, { autoAlpha: 0, duration: 0.3 }, "watch")
    .from(parts.watchScreen, { autoAlpha: 0, xPercent: 6, duration: 0.6 }, "watch+=0.15")
    .from(parts.played, { scaleX: 0, duration: 1.6, ease: "power2.inOut" }, "watch+=0.6")
    .fromTo(
      parts.knob,
      { left: "0%" },
      { left: PLAYED_SHARE, duration: 1.6, ease: "power2.inOut" },
      "<",
    )
    .fromTo(
      playback,
      { seconds: 0 },
      {
        seconds: CITED_SECONDS,
        duration: 1.6,
        ease: "power2.inOut",
        onUpdate: () => {
          parts.clock.textContent = formatDuration(playback.seconds);
        },
      },
      "<",
    )
    .from(parts.highlight, { "--glow": 0, duration: 0.5 })
    .to({}, { duration: 0.6 });
}

export function buildTourTimeline(root, scrollTrigger) {
  const parts = tourParts(root);
  const timeline = gsap.timeline({
    scrollTrigger,
    defaults: { ease: "power2.out" },
    onUpdate: () => {
      root.dataset.tourStep = stepAt(timeline);
    },
  });
  addQuestion(timeline, parts);
  addClick(timeline, parts);
  addPlayback(timeline, parts);
  return parts;
}

export function restoreFinishedTour(parts) {
  parts.clock.textContent = formatDuration(CITED_SECONDS);
}
