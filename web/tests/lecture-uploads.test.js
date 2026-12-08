import assert from "node:assert/strict";
import { test } from "node:test";
import {
  checkPiece,
  listVideosMissingLocally,
  looksLikeVideo,
  MAXIMUM_UPLOAD_BYTES,
  nextLectureNumber,
  parsePieceOffset,
  PERMISSION_NOT_CONFIRMED_MESSAGE,
  readUploadRequest,
  startOrResumeUpload,
  UPLOAD_PIECE_BYTES,
} from "../lib/lecture-uploads.js";

const validRequest = {
  lectureNumber: "12",
  title: " Scheduling ",
  fileName: "Lecture 12.MP4",
  sizeBytes: 50_000_000,
  durationSeconds: 3725.4,
  confirmPermission: true,
};

test("readUploadRequest normalizes the upload when every field is valid", () => {
  assert.deepEqual(readUploadRequest(validRequest), {
    ok: true,
    upload: {
      lectureNumber: 12,
      title: "Scheduling",
      extension: ".mp4",
      sizeBytes: 50_000_000,
      durationSeconds: 3725.4,
    },
  });
});

test("readUploadRequest refuses when the permission is not confirmed", () => {
  assert.deepEqual(readUploadRequest({ ...validRequest, confirmPermission: "yes" }), {
    ok: false,
    message: PERMISSION_NOT_CONFIRMED_MESSAGE,
  });
});

test("readUploadRequest refuses when the file is not mp4 or webm", () => {
  const form = readUploadRequest({ ...validRequest, fileName: "lecture.mov" });

  assert.equal(form.ok, false);
  assert.match(form.message, /Only \.mp4 and \.webm/);
});

test("readUploadRequest refuses when the file is larger than the limit", () => {
  const form = readUploadRequest({ ...validRequest, sizeBytes: MAXIMUM_UPLOAD_BYTES + 1 });

  assert.equal(form.ok, false);
  assert.match(form.message, /at most 4 GB/);
});

test("readUploadRequest refuses when the browser could not read a duration", () => {
  for (const durationSeconds of [null, 0, Infinity, "60"]) {
    const form = readUploadRequest({ ...validRequest, durationSeconds });

    assert.equal(form.ok, false, `for ${durationSeconds}`);
    assert.match(form.message, /could not read how long/);
  }
});

test("parsePieceOffset accepts only whole numbers when given text", () => {
  assert.equal(parsePieceOffset("0"), 0);
  assert.equal(parsePieceOffset("8388608"), 8388608);
  for (const rawOffset of [null, "", "-1", "1.5", "1e3", "abc"]) {
    assert.equal(parsePieceOffset(rawOffset), null, `for ${rawOffset}`);
  }
});

test("checkPiece accepts the piece when it starts where the file ends", () => {
  const piece = { offset: 100, pieceBytes: 50, receivedBytes: 100, sizeBytes: 150 };

  assert.deepEqual(checkPiece(piece), { ok: true });
});

test("checkPiece returns 409 when the piece starts somewhere else", () => {
  const check = checkPiece({ offset: 0, pieceBytes: 50, receivedBytes: 100, sizeBytes: 150 });

  assert.equal(check.status, 409);
  assert.match(check.message, /received 100 bytes/);
});

test("checkPiece returns 400 when the piece is empty or too large", () => {
  for (const pieceBytes of [0, UPLOAD_PIECE_BYTES + 1]) {
    const check = checkPiece({ offset: 0, pieceBytes, receivedBytes: 0, sizeBytes: 1e9 });

    assert.equal(check.status, 400, `for ${pieceBytes}`);
  }
});

test("checkPiece returns 400 when the piece goes past the declared size", () => {
  const check = checkPiece({ offset: 100, pieceBytes: 51, receivedBytes: 100, sizeBytes: 150 });

  assert.equal(check.status, 400);
  assert.match(check.message, /past the end/);
});

test("looksLikeVideo recognizes the file when it starts like an mp4 or webm", () => {
  const mp4 = Buffer.from([0, 0, 0, 0x20, 0x66, 0x74, 0x79, 0x70, 0x69, 0x73, 0x6f, 0x6d]);
  const webm = Buffer.from([0x1a, 0x45, 0xdf, 0xa3, 0, 0, 0, 0, 0, 0, 0, 0]);

  assert.equal(looksLikeVideo(mp4, ".mp4"), true);
  assert.equal(looksLikeVideo(webm, ".webm"), true);
  assert.equal(looksLikeVideo(webm, ".mp4"), false);
  assert.equal(looksLikeVideo(Buffer.from("not a video!"), ".webm"), false);
});

test("nextLectureNumber is one after the highest number when lectures exist", () => {
  assert.equal(nextLectureNumber([]), 1);
  assert.equal(nextLectureNumber([{ number: 2 }, { number: 7 }, { number: 3 }]), 8);
});

class FakeUploadDatabase {
  constructor({ lectureNumbers = [], uploads = [] } = {}) {
    this.lectureNumbers = lectureNumbers;
    this.uploads = uploads;
    this.nextId = 50;
  }

  async query(sql, parameters) {
    if (sql.startsWith("SELECT 1 FROM lectures")) {
      return { rows: this.lectureNumbers.includes(parameters[1]) ? [{}] : [] };
    }
    if (sql.startsWith("DELETE FROM lecture_uploads")) {
      this.uploads = this.uploads.filter((row) => row.id !== parameters[0]);
      return { rows: [] };
    }
    if (sql.includes("FROM lecture_uploads")) {
      return { rows: this.uploads.filter((row) => row.lecture_number === parameters[1]) };
    }
    if (sql.startsWith("INSERT INTO lecture_uploads")) {
      const [courseId, userId, lectureNumber, title, extension, sizeBytes] = parameters;
      const row = {
        id: this.nextId,
        course_id: courseId,
        user_id: userId,
        lecture_number: lectureNumber,
        title,
        file_extension: extension,
        size_bytes: String(sizeBytes),
      };
      this.nextId += 1;
      this.uploads.push(row);
      return { rows: [{ id: row.id }] };
    }
    throw new Error(`Unexpected query: ${sql}`);
  }
}

const upload = {
  lectureNumber: 12,
  title: "Scheduling",
  extension: ".mp4",
  sizeBytes: 50_000_000,
  durationSeconds: 3725.4,
};

const unfinishedRow = {
  id: 20,
  course_id: 7,
  user_id: 3,
  lecture_number: 12,
  title: "Scheduling",
  file_extension: ".mp4",
  size_bytes: "50000000",
};

test("startOrResumeUpload creates an upload when none exists for the number", async () => {
  const database = new FakeUploadDatabase();

  const started = await startOrResumeUpload(database, { courseId: 7, userId: 3, upload });

  assert.deepEqual(started, { uploadId: 50, resumed: false, replacedUploadId: null });
});

test("startOrResumeUpload resumes the upload when the same file was started before", async () => {
  const database = new FakeUploadDatabase({ uploads: [unfinishedRow] });

  const started = await startOrResumeUpload(database, { courseId: 7, userId: 3, upload });

  assert.deepEqual(started, { uploadId: 20, resumed: true, replacedUploadId: null });
  assert.equal(database.uploads.length, 1);
});

test("startOrResumeUpload replaces the upload when a different file was started", async () => {
  const database = new FakeUploadDatabase({ uploads: [unfinishedRow] });
  const otherFile = { ...upload, sizeBytes: 60_000_000 };

  const started = await startOrResumeUpload(database, {
    courseId: 7,
    userId: 3,
    upload: otherFile,
  });

  assert.deepEqual(started, { uploadId: 50, resumed: false, replacedUploadId: 20 });
  assert.deepEqual(
    database.uploads.map((row) => row.id),
    [50],
  );
});

test("startOrResumeUpload refuses when the lecture number already exists", async () => {
  const database = new FakeUploadDatabase({ lectureNumbers: [12] });

  const started = await startOrResumeUpload(database, { courseId: 7, userId: 3, upload });

  assert.deepEqual(started, { conflict: "Lecture 12 already exists in this course." });
});

test("listVideosMissingLocally lists only waiting videos when their file is absent", async () => {
  const database = {
    query: async () => ({
      rows: [
        { video_path: "courses/CS-OS/lecture-001/video.mp4" },
        { video_path: "courses/CS-OS/lecture-002/video.mp4" },
      ],
    }),
  };
  const presentFile = "/storage/courses/CS-OS/lecture-001/video.mp4";

  const missing = await listVideosMissingLocally(database, {
    storageRoot: "/storage",
    readFileSize: async (filePath) => (filePath === presentFile ? 10 : null),
  });

  assert.deepEqual(missing, ["courses/CS-OS/lecture-002/video.mp4"]);
});
