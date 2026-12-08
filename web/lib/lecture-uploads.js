import { insertLectureWithAudioJob } from "./lecture-import.js";
import { normalizeLectureNumber, normalizeLectureTitle, videoFileExtension } from "./lectures.js";
import { resolveStoragePath } from "./storage.js";

const UNIQUE_VIOLATION = "23505";
const PIECE_OFFSET_PATTERN = /^\d{1,15}$/;
const WEBM_SIGNATURE = [0x1a, 0x45, 0xdf, 0xa3];
const MP4_BOX_TYPE = "ftyp";

export const UPLOAD_PIECE_BYTES = 8 * 1024 * 1024;
export const MAXIMUM_UPLOAD_BYTES = 4 * 1024 * 1024 * 1024;
export const VIDEO_SIGNATURE_BYTES = 12;
export const PERMISSION_NOT_CONFIRMED_MESSAGE =
  "Confirm that the lecturer agreed to this recording being used in LectureRecall.";

function normalizeSizeBytes(rawSize) {
  if (!Number.isSafeInteger(rawSize) || rawSize <= 0) {
    throw new Error("The video file is empty or its size is unknown.");
  }
  if (rawSize > MAXIMUM_UPLOAD_BYTES) {
    throw new Error("Videos can be at most 4 GB. Export a smaller file first.");
  }
  return rawSize;
}

function normalizeDurationSeconds(rawDuration) {
  if (typeof rawDuration !== "number" || !Number.isFinite(rawDuration) || rawDuration <= 0) {
    throw new Error(
      "The browser could not read how long this video is, so students could not play it " +
        "either. Use an .mp4 file with H.264 video.",
    );
  }
  return rawDuration;
}

export function readUploadRequest(body) {
  if (body?.confirmPermission !== true) {
    return { ok: false, message: PERMISSION_NOT_CONFIRMED_MESSAGE };
  }
  try {
    return {
      ok: true,
      upload: {
        lectureNumber: normalizeLectureNumber(body.lectureNumber),
        title: normalizeLectureTitle(body.title),
        extension: videoFileExtension(body.fileName),
        sizeBytes: normalizeSizeBytes(body.sizeBytes),
        durationSeconds: normalizeDurationSeconds(body.durationSeconds),
      },
    };
  } catch (error) {
    return { ok: false, message: error.message };
  }
}

export function uploadPartialPath(uploadId) {
  return `uploads/upload-${uploadId}.partial`;
}

export function parsePieceOffset(rawOffset) {
  if (typeof rawOffset !== "string" || !PIECE_OFFSET_PATTERN.test(rawOffset)) {
    return null;
  }
  return Number(rawOffset);
}

export function checkPiece({ offset, pieceBytes, receivedBytes, sizeBytes }) {
  if (offset !== receivedBytes) {
    return {
      ok: false,
      status: 409,
      message: `The server has received ${receivedBytes} bytes. Send the piece that starts there.`,
    };
  }
  if (!Number.isSafeInteger(pieceBytes) || pieceBytes <= 0 || pieceBytes > UPLOAD_PIECE_BYTES) {
    return {
      ok: false,
      status: 400,
      message: `Send pieces of 1 to ${UPLOAD_PIECE_BYTES} bytes.`,
    };
  }
  if (offset + pieceBytes > sizeBytes) {
    return { ok: false, status: 400, message: "This piece goes past the end of the file." };
  }
  return { ok: true };
}

export function looksLikeVideo(firstBytes, extension) {
  if (extension === ".webm") {
    return WEBM_SIGNATURE.every((byte, index) => firstBytes[index] === byte);
  }
  if (extension === ".mp4") {
    return firstBytes.subarray(4, 8).toString("latin1") === MP4_BOX_TYPE;
  }
  return false;
}

export function nextLectureNumber(lectures) {
  return lectures.reduce((highest, lecture) => Math.max(highest, lecture.number), 0) + 1;
}

function uploadFromRow(row) {
  return {
    id: row.id,
    courseId: row.course_id,
    courseCode: row.course_code,
    userId: row.user_id,
    lectureNumber: row.lecture_number,
    title: row.title,
    extension: row.file_extension,
    sizeBytes: Number(row.size_bytes),
    durationSeconds: row.duration_seconds,
  };
}

const UPLOAD_COLUMNS = `lecture_uploads.id, lecture_uploads.course_id, lecture_uploads.user_id,
  lecture_uploads.lecture_number, lecture_uploads.title, lecture_uploads.file_extension,
  lecture_uploads.size_bytes, lecture_uploads.duration_seconds, courses.code AS course_code`;

export async function findUploadForTeacher(database, userId, uploadId) {
  const result = await database.query(
    `SELECT ${UPLOAD_COLUMNS}
       FROM lecture_uploads
       JOIN courses ON courses.id = lecture_uploads.course_id
       JOIN course_members ON course_members.course_id = lecture_uploads.course_id
      WHERE course_members.user_id = $1 AND course_members.role = 'teacher'
        AND lecture_uploads.id = $2`,
    [userId, uploadId],
  );
  return result.rows.length === 0 ? null : uploadFromRow(result.rows[0]);
}

async function findUnfinishedUpload(database, courseId, lectureNumber) {
  const result = await database.query(
    `SELECT ${UPLOAD_COLUMNS}
       FROM lecture_uploads
       JOIN courses ON courses.id = lecture_uploads.course_id
      WHERE lecture_uploads.course_id = $1 AND lecture_uploads.lecture_number = $2`,
    [courseId, lectureNumber],
  );
  return result.rows.length === 0 ? null : uploadFromRow(result.rows[0]);
}

async function lectureNumberIsTaken(database, courseId, lectureNumber) {
  const result = await database.query(
    "SELECT 1 FROM lectures WHERE course_id = $1 AND number = $2",
    [courseId, lectureNumber],
  );
  return result.rows.length > 0;
}

async function insertUpload(database, courseId, userId, upload) {
  const result = await database.query(
    `INSERT INTO lecture_uploads
       (course_id, user_id, lecture_number, title, file_extension, size_bytes, duration_seconds)
     VALUES ($1, $2, $3, $4, $5, $6, $7)
     RETURNING id`,
    [
      courseId,
      userId,
      upload.lectureNumber,
      upload.title,
      upload.extension,
      upload.sizeBytes,
      upload.durationSeconds,
    ],
  );
  return result.rows[0].id;
}

export async function deleteUpload(database, uploadId) {
  await database.query("DELETE FROM lecture_uploads WHERE id = $1", [uploadId]);
}

function isSameFile(existing, upload) {
  return existing.sizeBytes === upload.sizeBytes && existing.extension === upload.extension;
}

export async function startOrResumeUpload(database, { courseId, userId, upload }) {
  if (await lectureNumberIsTaken(database, courseId, upload.lectureNumber)) {
    return { conflict: `Lecture ${upload.lectureNumber} already exists in this course.` };
  }
  const existing = await findUnfinishedUpload(database, courseId, upload.lectureNumber);
  if (existing !== null && isSameFile(existing, upload)) {
    return { uploadId: existing.id, resumed: true, replacedUploadId: null };
  }
  if (existing !== null) {
    await deleteUpload(database, existing.id);
  }
  try {
    const uploadId = await insertUpload(database, courseId, userId, upload);
    return { uploadId, resumed: false, replacedUploadId: existing?.id ?? null };
  } catch (error) {
    if (error.code === UNIQUE_VIOLATION) {
      return { conflict: `Someone else is uploading lecture ${upload.lectureNumber} right now.` };
    }
    throw error;
  }
}

export async function finishUploadAsLecture(database, { upload, videoPath, moveVideo }) {
  await database.query("BEGIN");
  try {
    const lectureId = await insertLectureWithAudioJob(database, {
      courseId: upload.courseId,
      number: upload.lectureNumber,
      title: upload.title,
      videoPath,
      durationSeconds: upload.durationSeconds,
      uploadedBy: upload.userId,
    });
    await deleteUpload(database, upload.id);
    await moveVideo();
    await database.query("COMMIT");
    return lectureId;
  } catch (error) {
    await database.query("ROLLBACK");
    throw error;
  }
}

export async function listVideosMissingLocally(database, { storageRoot, readFileSize }) {
  const result = await database.query(
    "SELECT video_path FROM lectures WHERE status = 'imported' ORDER BY id",
  );
  const missing = [];
  for (const row of result.rows) {
    if ((await readFileSize(resolveStoragePath(storageRoot, row.video_path))) === null) {
      missing.push(row.video_path);
    }
  }
  return missing;
}
