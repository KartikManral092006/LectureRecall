import ui from "./ui.module.css";
import styles from "./StudyReview.module.css";

export default function ReviewFormButtons({ busy, onCancel }) {
  return (
    <div className={styles.actions}>
      <button type="submit" className={ui.button} aria-disabled={busy}>
        Save
      </button>
      <button type="button" className={ui.secondaryButton} onClick={onCancel}>
        Cancel
      </button>
    </div>
  );
}
