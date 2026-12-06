import Link from "next/link";
import { formatDuration } from "@/lib/time.js";
import styles from "./SearchResults.module.css";

export default function SearchResults({ results }) {
  return (
    <ol className={styles.results}>
      {results.map((result) => {
        const time = formatDuration(result.startSeconds);
        return (
          <li key={result.chunkId} className={styles.result}>
            <p className={styles.resultHeading}>
              <Link
                href={result.href}
                className={styles.time}
                aria-label={`Play lecture ${result.lectureNumber} from ${time}`}
              >
                {time}
              </Link>
              <span className={styles.lecture}>
                Lecture {result.lectureNumber}: {result.lectureTitle}
              </span>
            </p>
            <p className={styles.preview}>{result.preview}</p>
          </li>
        );
      })}
    </ol>
  );
}
