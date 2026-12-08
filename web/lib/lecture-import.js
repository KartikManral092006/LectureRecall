import { findCourseByCode, normalizeCourseCode } from "./courses.js";
import {
  lectureVideoPath,
  normalizeLectureNumber,
  normalizeLectureTitle,
  videoFileExtension,
} from "./lectures.js";
import { copyIntoStorage, readFileSize, removeStoredFile, resolveStoragePath } from "./storage.js";
import { checkProbedVideo } from "./video-probe.js";

async function checkImportRequest({ courseCode, lectureNumber, title, sourcePath, probeVideo }) {
  const request = {
    courseCode: normalizeCourseCode(courseCode),
    lectureNumber: normalizeLectureNumber(lectureNumber),
    title: normalizeLectureTitle(title),
    extension: videoFileExtension(sourcePath),
  };
  if ((await readFileSize(sourcePath)) === null) {
    throw new Error(`No video file at ${sourcePath}.`);
  }
  const videoDetails = checkProbedVideo(await probeVideo(sourcePath));
  return { ...request, videoDetails };
}

async function findCourseOrFail(database, courseCode) {
  const course = await findCourseByCode(database, courseCode);
  if (!course) {
    throw new Error(
      `No course with code ${courseCode}. Create it first with npm run create-course.`,
    );
  }
  return course;
}

async function ensureLectureNumberIsFree(database, course, lectureNumber) {
  const result = await database.query(
    "SELECT id FROM lectures WHERE course_id = $1 AND number = $2",
    [course.id, lectureNumber],
  );
  if (result.rows.length > 0) {
    throw new Error(
      `Lecture ${lectureNumber} already exists in ${course.code} (lecture id ${result.rows[0].id}).`,
    );
  }
}

export async function insertLectureWithAudioJob(database, lecture) {
  const inserted = await database.query(
    `INSERT INTO lectures (course_id, number, title, video_path, duration_seconds, uploaded_by)
     VALUES ($1, $2, $3, $4, $5, $6)
     RETURNING id`,
    [
      lecture.courseId,
      lecture.number,
      lecture.title,
      lecture.videoPath,
      lecture.durationSeconds,
      lecture.uploadedBy ?? null,
    ],
  );
  const lectureId = inserted.rows[0].id;
  await database.query("INSERT INTO jobs (kind, lecture_id) VALUES ('extract_audio', $1)", [
    lectureId,
  ]);
  return lectureId;
}

async function saveLectureWithAudioJob(database, lecture) {
  await database.query("BEGIN");
  try {
    const lectureId = await insertLectureWithAudioJob(database, lecture);
    await database.query("COMMIT");
    return lectureId;
  } catch (error) {
    await database.query("ROLLBACK");
    throw error;
  }
}

export async function importLecture(database, options) {
  const { storageRoot, probeVideo, courseCode, lectureNumber, title, sourcePath } = options;
  const request = await checkImportRequest({
    courseCode,
    lectureNumber,
    title,
    sourcePath,
    probeVideo,
  });
  const course = await findCourseOrFail(database, request.courseCode);
  await ensureLectureNumberIsFree(database, course, request.lectureNumber);
  const videoPath = lectureVideoPath(course.code, request.lectureNumber, request.extension);
  const absoluteVideoPath = resolveStoragePath(storageRoot, videoPath);
  await copyIntoStorage(sourcePath, absoluteVideoPath);
  const lecture = {
    courseId: course.id,
    number: request.lectureNumber,
    title: request.title,
    videoPath,
    durationSeconds: request.videoDetails.durationSeconds,
  };
  try {
    const lectureId = await saveLectureWithAudioJob(database, lecture);
    return { ...lecture, id: lectureId, course, videoDetails: request.videoDetails };
  } catch (error) {
    await removeStoredFile(absoluteVideoPath);
    throw error;
  }
}
