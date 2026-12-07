import Link from "next/link";
import { formatDuration } from "@/lib/time.js";
import styles from "./SearchResults.module.css";

export default function SearchResults({ results }) {
  return (
    <ol className={styles.results}>
      {results.map((result, index) => {
        const time = formatDuration(result.startSeconds);
        return (
          <li key={result.chunkId} className={styles.result} style={{ "--order": index }}>
            <Link
              href={result.href}
              className={styles.time}
              aria-label={`Play lecture ${result.lectureNumber} from ${time}`}
            >
              {time}
            </Link>
            <div className={styles.body}>
              <p className={styles.lecture}>
                Lecture {result.lectureNumber}: {result.lectureTitle}
              </p>
              <p className={styles.preview}>{result.preview}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
