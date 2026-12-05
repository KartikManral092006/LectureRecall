import assert from "node:assert/strict";
import { test } from "node:test";
import {
  findLectureForMember,
  formatDuration,
  lecturePagePath,
  lectureStatusLabel,
  lectureVideoPath,
  lectureVideoUrl,
  listLecturesForCourse,
  normalizeLectureNumber,
  normalizeLectureTitle,
  parseStartSeconds,
  startSecondsWithinLecture,
  videoContentType,
  videoFileExtension,
} from "../lib/lectures.js";

const lectureRow = {
  id: 12,
  course_id: 7,
  number: 3,
  title: "Scheduling",
  video_path: "courses/CS-OS/lecture-003/video.mp4",
  duration_seconds: 3725.4,
  status: "imported",
};

function fakeDatabase(rows) {
  const queries = [];
  return {
    queries,
    query: async (sql, parameters) => {
      queries.push({ sql, parameters });
      return { rows };
    },
  };
}

test("normalizeLectureNumber accepts positive whole numbers", () => {
  assert.equal(normalizeLectureNumber("1"), 1);
  assert.equal(normalizeLectureNumber(" 42 "), 42);
});

test("normalizeLectureNumber refuses anything that is not a positive whole number", () => {
  for (const rawNumber of ["0", "-1", "01", "1.5", "abc", "", "100000", undefined]) {
    assert.throws(() => normalizeLectureNumber(rawNumber), /is not valid/);
  }
});

test("normalizeLectureTitle trims the title and refuses an empty one", () => {
  assert.equal(normalizeLectureTitle("  Paging  "), "Paging");
  assert.throws(() => normalizeLectureTitle("   "), /must not be empty/);
});

test("videoFileExtension returns the lower-case extension when browsers play the format", () => {
  assert.equal(videoFileExtension("/videos/Lecture 1.MP4"), ".mp4");
  assert.equal(videoFileExtension("lecture.webm"), ".webm");
});

test("videoFileExtension refuses formats that browsers cannot play directly", () => {
  for (const filePath of ["lecture.mkv", "lecture.mov", "lecture.avi", "lecture"]) {
    assert.throws(() => videoFileExtension(filePath), /Only \.mp4 and \.webm/);
  }
});

test("videoContentType matches the stored file's extension", () => {
  assert.equal(videoContentType("courses/CS-OS/lecture-001/video.mp4"), "video/mp4");
  assert.equal(videoContentType("courses/CS-OS/lecture-001/video.webm"), "video/webm");
  assert.equal(videoContentType("courses/CS-OS/lecture-001/video.bin"), "application/octet-stream");
});

test("lectureVideoPath puts each lecture in its own zero-padded folder", () => {
  assert.equal(
    lectureVideoPath("CS-OS-2026", 7, ".mp4"),
    "courses/CS-OS-2026/lecture-007/video.mp4",
  );
  assert.equal(
    lectureVideoPath("CS-OS-2026", 1234, ".webm"),
    "courses/CS-OS-2026/lecture-1234/video.webm",
  );
});

test("formatDuration shows minutes and seconds when shorter than an hour", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(59.9), "0:59");
  assert.equal(formatDuration(2710), "45:10");
});

test("formatDuration shows hours when an hour or longer", () => {
  assert.equal(formatDuration(3600), "1:00:00");
  assert.equal(formatDuration(3725.4), "1:02:05");
  assert.equal(formatDuration(36000), "10:00:00");
});

test("lectureStatusLabel gives readable text for every status", () => {
  assert.equal(lectureStatusLabel("imported"), "Imported");
  assert.equal(lectureStatusLabel("audio_extracted"), "Audio extracted");
  assert.equal(lectureStatusLabel("indexed"), "Searchable");
  assert.equal(lectureStatusLabel("failed"), "Failed");
});

test("parseStartSeconds reads whole or decimal seconds", () => {
  assert.equal(parseStartSeconds("872"), 872);
  assert.equal(parseStartSeconds("872.5"), 872.5);
  assert.equal(parseStartSeconds("0"), 0);
});

test("parseStartSeconds starts from the beginning when t is missing or malformed", () => {
  for (const rawValue of [undefined, "", "-5", "abc", "1e3", " 872", "14:32", ["872", "900"]]) {
    assert.equal(parseStartSeconds(rawValue), 0, `expected ${rawValue} to give 0`);
  }
});

test("startSecondsWithinLecture keeps a start inside the lecture", () => {
  assert.equal(startSecondsWithinLecture(872, 3600), 872);
});

test("startSecondsWithinLecture starts from the beginning when t is past the end", () => {
  assert.equal(startSecondsWithinLecture(3600, 3600), 0);
  assert.equal(startSecondsWithinLecture(5000, 3600), 0);
});

test("lecturePagePath adds t only when there is a start time", () => {
  assert.equal(lecturePagePath(12), "/lectures/12");
  assert.equal(lecturePagePath(12, 0), "/lectures/12");
  assert.equal(lecturePagePath(12, 872), "/lectures/12?t=872");
});

test("lectureVideoUrl points at the members-only video route", () => {
  assert.equal(lectureVideoUrl(12), "/api/lectures/12/video");
});

test("listLecturesForCourse returns lectures in number order with readable field names", async () => {
  const database = fakeDatabase([lectureRow]);

  const lectures = await listLecturesForCourse(database, 7);

  assert.deepEqual(lectures, [
    {
      id: 12,
      courseId: 7,
      number: 3,
      title: "Scheduling",
      videoPath: "courses/CS-OS/lecture-003/video.mp4",
      durationSeconds: 3725.4,
      status: "imported",
    },
  ]);
  assert.match(database.queries[0].sql, /ORDER BY number/);
  assert.deepEqual(database.queries[0].parameters, [7]);
});

test("findLectureForMember returns the lecture and the membership when the user is a member", async () => {
  const database = fakeDatabase([
    { ...lectureRow, course_code: "CS-OS", course_title: "Operating Systems", role: "student" },
  ]);

  const found = await findLectureForMember(database, 3, 12);

  assert.equal(found.lecture.title, "Scheduling");
  assert.deepEqual(found.membership, {
    courseId: 7,
    code: "CS-OS",
    title: "Operating Systems",
    role: "student",
  });
  assert.deepEqual(database.queries[0].parameters, [3, 12]);
});

test("findLectureForMember returns null when the user is not a member or the lecture is missing", async () => {
  assert.equal(await findLectureForMember(fakeDatabase([]), 3, 12), null);
});
