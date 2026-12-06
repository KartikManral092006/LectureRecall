import Link from "next/link";
import styles from "./StudyReview.module.css";
import ui from "./ui.module.css";

export default function ReviewItemHeader({ status, edited, momentHref, momentLabel }) {
  return (
    <p className={styles.itemHeader}>
      <span className={status === "approved" ? styles.approvedBadge : ui.badge}>
        {status === "approved" ? "Approved" : "Draft"}
      </span>
      {edited && <span className={ui.badge}>Edited by a teacher</span>}
      <Link href={momentHref} className={ui.tapLink}>
        {momentLabel}
      </Link>
    </p>
  );
}
