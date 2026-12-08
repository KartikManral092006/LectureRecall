import assert from "node:assert/strict";
import { mkdtemp, readFile, readdir, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { importLecture } from "../lib/lecture-import.js";

const operatingSystems = { id: 7, code: "CS-OS", title: "Operating Systems" };
const goodVideoDetails = { durationSeconds: 3725.4, videoCodec: "h264", audioCodec: "aac" };

class FakeLectureDatabase {
  constructor({ courses = [operatingSystems], lectures = [], failOn = null } = {}) {
    this.courses = courses;
    this.lectures = lectures;
    this.jobs = [];
    this.failOn = failOn;
    this.statements = [];
  }

  async query(sql, parameters = []) {
    this.statements.push(sql.split("\n")[0].trim());
    if (this.failOn && sql.startsWith(this.failOn)) {
      throw new Error("database is unavailable");
    }
    if (["BEGIN", "COMMIT", "ROLLBACK"].includes(sql)) {
      return { rows: [] };
    }
    if (sql.startsWith("SELECT id, code, title FROM courses")) {
      return { rows: this.courses.filter((course) => course.code === parameters[0]) };
    }
    if (sql.startsWith("SELECT id FROM lectures")) {
      const [courseId, number] = parameters;
      const matches = this.lectures.filter(
        (lecture) => lecture.courseId === courseId && lecture.number === number,
      );
      return { rows: matches.map((lecture) => ({ id: lecture.id })) };
    }
    if (sql.startsWith("INSERT INTO lectures")) {
      const [courseId, number, title, videoPath, durationSeconds] = parameters;
      const id = this.lectures.length + 1;
      this.lectures.push({ id, courseId, number, title, videoPath, durationSeconds });
      return { rows: [{ id }] };
    }
    if (sql.startsWith("INSERT INTO jobs")) {
      this.jobs.push({ sql, lectureId: parameters[0] });
      return { rows: [] };
    }
    throw new Error(`Unexpected query: ${sql}`);
  }
}

async function makeWorkspace(testContext, videoFileName = "lecture.mp4") {
  const workspace = await mkdtemp(path.join(os.tmpdir(), "lecturerecall-import-"));
  testContext.after(() => rm(workspace, { recursive: true, force: true }));
  const sourcePath = path.join(workspace, videoFileName);
  await writeFile(sourcePath, "pretend this is a video");
  return { sourcePath, storageRoot: path.join(workspace, "storage") };
}

function fakeProbe(videoDetails = goodVideoDetails) {
  const probedFiles = [];
  return {
    probedFiles,
    probeVideo: async (filePath) => {
      probedFiles.push(filePath);
      return videoDetails;
    },
  };
}

function importOptions(workspace, probe, overrides = {}) {
  return {
    storageRoot: workspace.storageRoot,
    probeVideo: probe.probeVideo,
    courseCode: "cs-os",
    lectureNumber: "12",
    title: "  Scheduling  ",
    sourcePath: workspace.sourcePath,
    ...overrides,
  };
}

async function storedFiles(storageRoot) {
  try {
    return await readdir(storageRoot, { recursive: true });
  } catch (error) {
    if (error.code === "ENOENT") {
      return [];
    }
    throw error;
  }
}

test("importLecture copies the video into the lecture folder when everything is valid", async (testContext) => {
  const workspace = await makeWorkspace(testContext);
  const database = new FakeLectureDatabase();

  const lecture = await importLecture(database, importOptions(workspace, fakeProbe()));

  assert.equal(lecture.videoPath, "courses/CS-OS/lecture-012/video.mp4");
  const storedVideo = path.join(workspace.storageRoot, lecture.videoPath);
  assert.equal(await readFile(storedVideo, "utf8"), "pretend this is a video");
  assert.equal(await readFile(workspace.sourcePath, "utf8"), "pretend this is a video");
  const partialFiles = (await storedFiles(workspace.storageRoot)).filter((name) =>
    name.endsWith(".partial"),
  );
  assert.deepEqual(partialFiles, []);
});

test("importLecture saves the lecture and an extract_audio job in one transaction when the import is valid", async (testContext) => {
  const workspace = await makeWorkspace(testContext);
  const database = new FakeLectureDatabase();

  const lecture = await importLecture(database, importOptions(workspace, fakeProbe()));

  assert.deepEqual(database.lectures, [
    {
      id: lecture.id,
      courseId: 7,
      number: 12,
      title: "Scheduling",
      videoPath: "courses/CS-OS/lecture-012/video.mp4",
      durationSeconds: 3725.4,
    },
  ]);
  assert.equal(database.jobs.length, 1);
  assert.match(database.jobs[0].sql, /'extract_audio'/);
  assert.equal(database.jobs[0].lectureId, lecture.id);
  const transaction = database.statements.slice(-4);
  assert.deepEqual(transaction, [
    "BEGIN",
    "INSERT INTO lectures (course_id, number, title, video_path, duration_seconds, uploaded_by)",
    "INSERT INTO jobs (kind, lecture_id) VALUES ('extract_audio', $1)",
    "COMMIT",
  ]);
});

test("importLecture refuses before copying anything when the lecture number is taken", async (testContext) => {
  const workspace = await makeWorkspace(testContext);
  const database = new FakeLectureDatabase({
    lectures: [{ id: 40, courseId: 7, number: 12, title: "Old" }],
  });

  await assert.rejects(
    importLecture(database, importOptions(workspace, fakeProbe())),
    /Lecture 12 already exists in CS-OS \(lecture id 40\)/,
  );
  assert.deepEqual(await storedFiles(workspace.storageRoot), []);
});

test("importLecture removes the copied video when saving to the database fails", async (testContext) => {
  const workspace = await makeWorkspace(testContext);
  const database = new FakeLectureDatabase({ failOn: "INSERT INTO jobs" });

  await assert.rejects(
    importLecture(database, importOptions(workspace, fakeProbe())),
    /database is unavailable/,
  );
  assert.equal(database.statements.at(-1), "ROLLBACK");
  const videoFile = path.join(workspace.storageRoot, "courses/CS-OS/lecture-012/video.mp4");
  await assert.rejects(readFile(videoFile), { code: "ENOENT" });
});

test("importLecture refuses when the course does not exist", async (testContext) => {
  const workspace = await makeWorkspace(testContext);
  const database = new FakeLectureDatabase({ courses: [] });

  await assert.rejects(
    importLecture(database, importOptions(workspace, fakeProbe())),
    /No course with code CS-OS/,
  );
});

test("importLecture refuses without running ffprobe when the file is missing", async (testContext) => {
  const workspace = await makeWorkspace(testContext);
  const probe = fakeProbe();
  const missingFile = path.join(path.dirname(workspace.sourcePath), "missing.mp4");

  await assert.rejects(
    importLecture(
      new FakeLectureDatabase(),
      importOptions(workspace, probe, { sourcePath: missingFile }),
    ),
    /No video file at/,
  );
  assert.deepEqual(probe.probedFiles, []);
});

test("importLecture refuses when the video has no audio track", async (testContext) => {
  const workspace = await makeWorkspace(testContext);
  const probe = fakeProbe({ ...goodVideoDetails, audioCodec: null });

  await assert.rejects(
    importLecture(new FakeLectureDatabase(), importOptions(workspace, probe)),
    /no audio stream/,
  );
  assert.deepEqual(await storedFiles(workspace.storageRoot), []);
});

test("importLecture refuses when browsers cannot play the format directly", async (testContext) => {
  const workspace = await makeWorkspace(testContext, "lecture.mkv");

  await assert.rejects(
    importLecture(new FakeLectureDatabase(), importOptions(workspace, fakeProbe())),
    /Only \.mp4 and \.webm/,
  );
});
