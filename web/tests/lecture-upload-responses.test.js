import assert from "node:assert/strict";
import { mkdtemp, readFile, rm, writeFile, mkdir } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import {
  UPLOAD_ENDED_MESSAGE,
  NOT_A_TEACHER_TO_UPLOAD_MESSAGE,
  NOT_A_VIDEO_MESSAGE,
  UPLOAD_INCOMPLETE_MESSAGE,
  UPLOAD_NOT_AVAILABLE_MESSAGE,
  respondToCancelUpload,
  respondToFinishUpload,
  respondToStartUpload,
  respondToUploadPiece,
} from "../lib/lecture-upload-responses.js";
import { UPLOAD_PIECE_BYTES } from "../lib/lecture-uploads.js";
import {
  appendToFile,
  moveWithinStorage,
  readFileSize,
  readFirstBytes,
  removeStoredFile,
} from "../lib/storage.js";

const teacher = { id: 3, name: "Asha", email: "asha@example.com" };
const student = { id: 4, name: "Ravi", email: "ravi@example.com" };
const memberships = {
  3: { courseId: 7, code: "CS-OS", title: "Operating Systems", role: "teacher" },
  4: { courseId: 7, code: "CS-OS", title: "Operating Systems", role: "student" },
};
const mp4Start = Buffer.from([0, 0, 0, 0x20, 0x66, 0x74, 0x79, 0x70, 0x69, 0x73, 0x6f, 0x6d]);
const files = { readFileSize, appendToFile, moveWithinStorage, removeStoredFile, readFirstBytes };

async function makeStorage(testContext) {
  const storageRoot = await mkdtemp(path.join(os.tmpdir(), "lecturerecall-upload-"));
  testContext.after(() => rm(storageRoot, { recursive: true, force: true }));
  return storageRoot;
}

function savedUpload(sizeBytes) {
  return {
    id: 20,
    courseId: 7,
    courseCode: "CS-OS",
    userId: 3,
    lectureNumber: 12,
    title: "Scheduling",
    extension: ".mp4",
    sizeBytes,
    durationSeconds: 3725.4,
  };
}

function fakeStore(upload) {
  const store = {
    deleted: [],
    finished: [],
    started: [],
    startResult: { uploadId: 20, resumed: false, replacedUploadId: null },
    async startOrResumeUpload(options) {
      store.started.push(options);
      return store.startResult;
    },
    async findUploadForTeacher(userId, uploadId) {
      return userId === teacher.id && uploadId === upload.id ? upload : null;
    },
    async deleteUpload(uploadId) {
      store.deleted.push(uploadId);
    },
    async finishUploadAsLecture(options) {
      await options.moveVideo();
      store.finished.push(options.videoPath);
      return 41;
    },
  };
  return store;
}

function startRequest(body) {
  return new Request("http://localhost:3000/api/courses/7/uploads", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

function pieceRequest(offset, bytes) {
  return new Request(`http://localhost:3000/api/uploads/20?offset=${offset}`, {
    method: "PUT",
    headers: { "content-length": String(bytes.length) },
    body: bytes,
  });
}

const validStart = {
  lectureNumber: "12",
  title: "Scheduling",
  fileName: "lecture.mp4",
  sizeBytes: 24,
  durationSeconds: 3725.4,
  confirmPermission: true,
};

async function start(testContext, { user = teacher, store = fakeStore(savedUpload(24)) } = {}) {
  const storageRoot = await makeStorage(testContext);
  const response = await respondToStartUpload({
    rawCourseId: "7",
    request: startRequest(validStart),
    getCurrentUser: async () => user,
    findMembership: async (userId) => memberships[userId] ?? null,
    store,
    files,
    storageRoot,
  });
  return { response, store, storageRoot };
}

test("respondToStartUpload starts at zero bytes when a teacher starts a new upload", async (t) => {
  const { response, store } = await start(t);

  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {
    uploadId: 20,
    receivedBytes: 0,
    pieceBytes: UPLOAD_PIECE_BYTES,
  });
  assert.equal(store.started[0].courseId, 7);
  assert.equal(store.started[0].userId, 3);
});

test("respondToStartUpload refuses when the user is a student of the course", async (t) => {
  const { response, store } = await start(t, { user: student });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: NOT_A_TEACHER_TO_UPLOAD_MESSAGE });
  assert.deepEqual(store.started, []);
});

test("respondToStartUpload deletes the old partial file when the upload was replaced", async (t) => {
  const store = fakeStore(savedUpload(24));
  store.startResult = { uploadId: 21, resumed: false, replacedUploadId: 20 };
  const storageRoot = await makeStorage(t);
  await mkdir(path.join(storageRoot, "uploads"));
  await writeFile(path.join(storageRoot, "uploads/upload-20.partial"), "old bytes");

  await respondToStartUpload({
    rawCourseId: "7",
    request: startRequest(validStart),
    getCurrentUser: async () => teacher,
    findMembership: async (userId) => memberships[userId] ?? null,
    store,
    files,
    storageRoot,
  });

  assert.equal(await readFileSize(path.join(storageRoot, "uploads/upload-20.partial")), null);
});

async function sendPiece(storageRoot, offset, bytes, user = teacher) {
  return respondToUploadPiece({
    rawUploadId: "20",
    request: pieceRequest(offset, bytes),
    getCurrentUser: async () => user,
    store: fakeStore(savedUpload(24)),
    files,
    storageRoot,
  });
}

test("respondToUploadPiece appends the pieces when they arrive in order", async (t) => {
  const storageRoot = await makeStorage(t);
  const video = Buffer.concat([mp4Start, Buffer.from("rest of file")]);

  const first = await sendPiece(storageRoot, 0, video.subarray(0, 12));
  const second = await sendPiece(storageRoot, 12, video.subarray(12));

  assert.deepEqual(await first.json(), { receivedBytes: 12 });
  assert.deepEqual(await second.json(), { receivedBytes: 24 });
  assert.deepEqual(await readFile(path.join(storageRoot, "uploads/upload-20.partial")), video);
});

test("respondToUploadPiece returns the received count when a piece is sent twice", async (t) => {
  const storageRoot = await makeStorage(t);
  await sendPiece(storageRoot, 0, mp4Start);

  const repeated = await sendPiece(storageRoot, 0, mp4Start);

  assert.equal(repeated.status, 409);
  assert.equal((await repeated.json()).receivedBytes, 12);
  assert.equal(await readFileSize(path.join(storageRoot, "uploads/upload-20.partial")), 12);
});

test("respondToUploadPiece refuses when the upload belongs to another course", async (t) => {
  const storageRoot = await makeStorage(t);

  const response = await sendPiece(storageRoot, 0, mp4Start, student);

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: UPLOAD_NOT_AVAILABLE_MESSAGE });
});

async function finish(storageRoot, store) {
  return respondToFinishUpload({
    rawUploadId: "20",
    getCurrentUser: async () => teacher,
    store,
    files,
    storageRoot,
  });
}

test("respondToFinishUpload moves the video into the lecture folder when complete", async (t) => {
  const storageRoot = await makeStorage(t);
  const video = Buffer.concat([mp4Start, Buffer.from("rest of file")]);
  await sendPiece(storageRoot, 0, video);
  const store = fakeStore(savedUpload(24));

  const response = await finish(storageRoot, store);

  assert.equal(response.status, 201);
  assert.deepEqual(await response.json(), { lectureId: 41, processingStarted: false });
  assert.deepEqual(store.finished, ["courses/CS-OS/lecture-012/video.mp4"]);
  const finalPath = path.join(storageRoot, "courses/CS-OS/lecture-012/video.mp4");
  assert.deepEqual(await readFile(finalPath), video);
  assert.equal(await readFileSize(path.join(storageRoot, "uploads/upload-20.partial")), null);
});

test("respondToFinishUpload returns 409 when bytes are still missing", async (t) => {
  const storageRoot = await makeStorage(t);
  await sendPiece(storageRoot, 0, mp4Start);
  const store = fakeStore(savedUpload(24));

  const response = await finish(storageRoot, store);

  assert.equal(response.status, 409);
  assert.deepEqual(await response.json(), { error: UPLOAD_INCOMPLETE_MESSAGE });
  assert.deepEqual(store.finished, []);
});

test("respondToFinishUpload refuses when the file does not start like a video", async (t) => {
  const storageRoot = await makeStorage(t);
  await sendPiece(storageRoot, 0, Buffer.from("this is not a video file"));
  const store = fakeStore(savedUpload(24));

  const response = await finish(storageRoot, store);

  assert.equal(response.status, 400);
  assert.deepEqual(await response.json(), { error: NOT_A_VIDEO_MESSAGE });
  assert.deepEqual(store.finished, []);
});

test("respondToCancelUpload deletes the row and the partial file when a teacher cancels", async (t) => {
  const storageRoot = await makeStorage(t);
  await sendPiece(storageRoot, 0, mp4Start);
  const store = fakeStore(savedUpload(24));

  const response = await respondToCancelUpload({
    rawUploadId: "20",
    getCurrentUser: async () => teacher,
    store,
    files,
    storageRoot,
  });

  assert.equal(response.status, 204);
  assert.deepEqual(store.deleted, [20]);
  assert.equal(await readFileSize(path.join(storageRoot, "uploads/upload-20.partial")), null);
});

test("respondToUploadPiece deletes the piece when the upload ended while it arrived", async (t) => {
  const storageRoot = await makeStorage(t);
  const store = fakeStore(savedUpload(24));
  const lookUpUpload = store.findUploadForTeacher;
  let lookups = 0;
  store.findUploadForTeacher = async (userId, uploadId) => {
    lookups += 1;
    return lookups === 1 ? lookUpUpload(userId, uploadId) : null;
  };

  const response = await respondToUploadPiece({
    rawUploadId: "20",
    request: pieceRequest(0, mp4Start),
    getCurrentUser: async () => teacher,
    store,
    files,
    storageRoot,
  });

  assert.equal(response.status, 410);
  assert.deepEqual(await response.json(), { error: UPLOAD_ENDED_MESSAGE });
  assert.equal(await readFileSize(path.join(storageRoot, "uploads/upload-20.partial")), null);
});

test("respondToFinishUpload starts processing when the lecture is saved", async (t) => {
  const storageRoot = await makeStorage(t);
  await sendPiece(storageRoot, 0, Buffer.concat([mp4Start, Buffer.from("rest of file")]));
  let starts = 0;

  const response = await respondToFinishUpload({
    rawUploadId: "20",
    getCurrentUser: async () => teacher,
    store: fakeStore(savedUpload(24)),
    files,
    storageRoot,
    startProcessing: async () => {
      starts += 1;
      return { started: true };
    },
  });

  assert.deepEqual(await response.json(), { lectureId: 41, processingStarted: true });
  assert.equal(starts, 1);
});
