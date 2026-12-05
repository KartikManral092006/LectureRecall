import { parseArgs } from "node:util";
import { runScript, withDatabaseClient } from "../lib/database-client.js";
import { importLecture } from "../lib/lecture-import.js";
import { formatDuration } from "../lib/lectures.js";
import { readStorageRoot } from "../lib/settings.js";
import { browserPlaybackWarning, probeVideo } from "../lib/video-probe.js";

const USAGE =
  "Usage: npm run import-lecture -- --course CS-OS-2026 --number 1 " +
  '--title "Processes and threads" --file /path/to/lecture.mp4';

function readArguments() {
  const { values } = parseArgs({
    options: {
      course: { type: "string" },
      number: { type: "string" },
      title: { type: "string" },
      file: { type: "string" },
    },
  });
  if (!values.course || !values.number || !values.title || !values.file) {
    throw new Error(USAGE);
  }
  return values;
}

function reportImport(lecture) {
  console.log(
    `Imported lecture ${lecture.number} "${lecture.title}" into ${lecture.course.code} ` +
      `(lecture id ${lecture.id}, ${formatDuration(lecture.durationSeconds)}).`,
  );
  console.log(`Video stored at ${lecture.videoPath} inside STORAGE_ROOT.`);
  console.log("An extract_audio job is queued for the worker.");
  const warning = browserPlaybackWarning(lecture.videoDetails);
  if (warning) {
    console.warn(`Warning: ${warning}`);
  }
}

async function main() {
  const values = readArguments();
  const storageRoot = readStorageRoot();
  const lecture = await withDatabaseClient((client) =>
    importLecture(client, {
      storageRoot,
      probeVideo,
      courseCode: values.course,
      lectureNumber: values.number,
      title: values.title,
      sourcePath: values.file,
    }),
  );
  reportImport(lecture);
}

runScript(main);
