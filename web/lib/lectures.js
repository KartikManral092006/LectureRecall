import path from "node:path";

const LECTURE_NUMBER_PATTERN = /^[1-9]\d{0,4}$/;
const START_SECONDS_PATTERN = /^\d{1,6}(\.\d{1,3})?$/;
const VIDEO_CONTENT_TYPES = { ".mp4": "video/mp4", ".webm": "video/webm" };
const STATUS_LABELS = {
  imported: "Imported",
  audio_extracted: "Audio extracted",
  transcribed: "Transcribed",
  indexed: "Searchable",
  failed: "Failed",
};

export function normalizeLectureNumber(rawNumber) {
  const text = String(rawNumber ?? "").trim();
  if (!LECTURE_NUMBER_PATTERN.test(text)) {
    throw new Error(`Lecture number "${text}" is not valid. Use a whole number from 1, like 12.`);
  }
  return Number(text);
}

export function normalizeLectureTitle(rawTitle) {
  const title = String(rawTitle ?? "").trim();
  if (!title) {
    throw new Error("Lecture title must not be empty.");
  }
  return title;
}

export function videoFileExtension(filePath) {
  const extension = path.extname(String(filePath ?? "")).toLowerCase();
  if (!Object.hasOwn(VIDEO_CONTENT_TYPES, extension)) {
    throw new Error(
      "Only .mp4 and .webm videos can be imported, because browsers play them directly. " +
        "Convert other formats first, for example: ffmpeg -i lecture.mkv -c copy lecture.mp4",
    );
  }
  return extension;
}

export function videoContentType(videoPath) {
  const extension = path.extname(videoPath).toLowerCase();
  return VIDEO_CONTENT_TYPES[extension] ?? "application/octet-stream";
}

export function lectureFolder(courseCode, lectureNumber) {
  return `courses/${courseCode}/lecture-${String(lectureNumber).padStart(3, "0")}`;
}

export function lectureVideoPath(courseCode, lectureNumber, extension) {
  return `${lectureFolder(courseCode, lectureNumber)}/video${extension}`;
}

export function formatDuration(totalSeconds) {
  const wholeSeconds = Math.floor(totalSeconds);
  const hours = Math.floor(wholeSeconds / 3600);
  const minutes = Math.floor((wholeSeconds % 3600) / 60);
  const paddedSeconds = String(wholeSeconds % 60).padStart(2, "0");
  if (hours === 0) {
    return `${minutes}:${paddedSeconds}`;
  }
  return `${hours}:${String(minutes).padStart(2, "0")}:${paddedSeconds}`;
}

export function lectureStatusLabel(status) {
  return STATUS_LABELS[status] ?? status;
}

export function parseStartSeconds(rawValue) {
  if (typeof rawValue !== "string" || !START_SECONDS_PATTERN.test(rawValue)) {
    return 0;
  }
  return Number(rawValue);
}

export function startSecondsWithinLecture(startSeconds, durationSeconds) {
  return startSeconds < durationSeconds ? startSeconds : 0;
}

export function lecturePagePath(lectureId, startSeconds = 0) {
  if (startSeconds > 0) {
    return `/lectures/${lectureId}?t=${startSeconds}`;
  }
  return `/lectures/${lectureId}`;
}

export function lectureVideoUrl(lectureId) {
  return `/api/lectures/${lectureId}/video`;
}

function lectureFromRow(row) {
  return {
    id: row.id,
    courseId: row.course_id,
    number: row.number,
    title: row.title,
    videoPath: row.video_path,
    durationSeconds: row.duration_seconds,
    status: row.status,
  };
}

export async function listLecturesForCourse(database, courseId) {
  const result = await database.query(
    `SELECT id, course_id, number, title, video_path, duration_seconds, status
       FROM lectures
      WHERE course_id = $1
      ORDER BY number`,
    [courseId],
  );
  return result.rows.map(lectureFromRow);
}

export async function findLectureForMember(database, userId, lectureId) {
  const result = await database.query(
    `SELECT lectures.id, lectures.course_id, lectures.number, lectures.title,
            lectures.video_path, lectures.duration_seconds, lectures.status,
            courses.code AS course_code, courses.title AS course_title, course_members.role
       FROM lectures
       JOIN courses ON courses.id = lectures.course_id
       JOIN course_members ON course_members.course_id = lectures.course_id
      WHERE course_members.user_id = $1 AND lectures.id = $2`,
    [userId, lectureId],
  );
  if (result.rows.length === 0) {
    return null;
  }
  const row = result.rows[0];
  return {
    lecture: lectureFromRow(row),
    membership: {
      courseId: row.course_id,
      code: row.course_code,
      title: row.course_title,
      role: row.role,
    },
  };
}
