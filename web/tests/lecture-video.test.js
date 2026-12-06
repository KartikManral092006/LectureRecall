import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { after, before, test } from "node:test";
import { LECTURE_NOT_AVAILABLE_MESSAGE, SIGN_IN_REQUIRED_MESSAGE } from "../lib/access.js";
import { FILE_MISSING_MESSAGE } from "../lib/file-response.js";
import { respondWithLectureVideo } from "../lib/lecture-video.js";

const videoPath = "courses/CS-OS/lecture-012/video.mp4";
const videoBytes = Buffer.from(Array.from({ length: 1000 }, (_, index) => index % 256));
const signedInUser = { id: 3, name: "Asha", email: "asha@example.com" };
const membership = { courseId: 7, code: "CS-OS", title: "Operating Systems", role: "student" };
const lecture = {
  id: 12,
  courseId: 7,
  number: 12,
  title: "Scheduling",
  videoPath,
  durationSeconds: 3600,
  status: "imported",
};

let storageRoot;

before(async () => {
  storageRoot = await mkdtemp(path.join(os.tmpdir(), "lecturerecall-video-"));
  await mkdir(path.join(storageRoot, path.dirname(videoPath)), { recursive: true });
  await writeFile(path.join(storageRoot, videoPath), videoBytes);
});

after(async () => {
  await rm(storageRoot, { recursive: true, force: true });
});

function fakeLookups({ user, lecturesByMember = { "3:12": { lecture, membership } } }) {
  const lectureLookups = [];
  return {
    lectureLookups,
    getCurrentUser: async () => user,
    findLectureForMember: async (userId, lectureId) => {
      lectureLookups.push({ userId, lectureId });
      return lecturesByMember[`${userId}:${lectureId}`] ?? null;
    },
  };
}

function videoRequest({ rangeHeader, method = "GET" } = {}) {
  const headers = rangeHeader ? { range: rangeHeader } : {};
  return new Request("http://localhost:3000/api/lectures/12/video", { method, headers });
}

async function respond({ user, rawLectureId = "12", rangeHeader, method, lecturesByMember }) {
  const lookups = fakeLookups({ user, lecturesByMember });
  const response = await respondWithLectureVideo({
    request: videoRequest({ rangeHeader, method }),
    rawLectureId,
    storageRoot,
    getCurrentUser: lookups.getCurrentUser,
    findLectureForMember: lookups.findLectureForMember,
  });
  return { response, lectureLookups: lookups.lectureLookups };
}

async function bodyBytes(response) {
  return Buffer.from(await response.arrayBuffer());
}

test("video route returns 401 without looking up the lecture when signed out", async () => {
  const { response, lectureLookups } = await respond({ user: null, rangeHeader: "bytes=0-99" });

  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: SIGN_IN_REQUIRED_MESSAGE });
  assert.deepEqual(lectureLookups, []);
});

test("video route returns 403 when the user is not a member of the lecture's course", async () => {
  const outsider = { ...signedInUser, id: 4 };

  const { response, lectureLookups } = await respond({ user: outsider, rangeHeader: "bytes=0-99" });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: LECTURE_NOT_AVAILABLE_MESSAGE });
  assert.deepEqual(lectureLookups, [{ userId: 4, lectureId: 12 }]);
});

test("video route returns the same 403 when the lecture does not exist", async () => {
  const { response } = await respond({ user: signedInUser, rawLectureId: "999" });

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: LECTURE_NOT_AVAILABLE_MESSAGE });
});

test("video route returns 403 without querying when the lecture id is malformed", async () => {
  const { response, lectureLookups } = await respond({
    user: signedInUser,
    rawLectureId: "12 OR 1=1",
  });

  assert.equal(response.status, 403);
  assert.deepEqual(lectureLookups, []);
});

test("video route sends exactly the requested bytes with 206 when a member asks for a range", async () => {
  const { response } = await respond({ user: signedInUser, rangeHeader: "bytes=100-199" });

  assert.equal(response.status, 206);
  assert.equal(response.headers.get("content-range"), "bytes 100-199/1000");
  assert.equal(response.headers.get("content-length"), "100");
  assert.equal(response.headers.get("content-type"), "video/mp4");
  assert.deepEqual(await bodyBytes(response), videoBytes.subarray(100, 200));
});

test("video route sends the whole file with 200 when a member sends no range", async () => {
  const { response } = await respond({ user: signedInUser });

  assert.equal(response.status, 200);
  assert.equal(response.headers.get("accept-ranges"), "bytes");
  assert.equal(response.headers.get("content-length"), "1000");
  assert.equal(response.headers.get("content-range"), null);
  assert.deepEqual(await bodyBytes(response), videoBytes);
});

test("video route returns 416 with the file size when the range starts past the end", async () => {
  const { response } = await respond({ user: signedInUser, rangeHeader: "bytes=5000-" });

  assert.equal(response.status, 416);
  assert.equal(response.headers.get("content-range"), "bytes */1000");
});

test("video route sends headers but no body when the request is HEAD", async () => {
  const { response } = await respond({
    user: signedInUser,
    rangeHeader: "bytes=0-99",
    method: "HEAD",
  });

  assert.equal(response.status, 206);
  assert.equal(response.headers.get("content-range"), "bytes 0-99/1000");
  assert.equal(response.headers.get("content-length"), "100");
  assert.equal(response.body, null);
});

test("video route marks the response private when serving a video so shared caches never keep it", async () => {
  const { response } = await respond({ user: signedInUser, rangeHeader: "bytes=0-9" });

  assert.equal(response.headers.get("cache-control"), "private, no-store");
  assert.equal(response.headers.get("x-content-type-options"), "nosniff");
});

test("video route returns 404 to a member when the file is missing from storage", async () => {
  const missingLecture = { ...lecture, videoPath: "courses/CS-OS/lecture-099/video.mp4" };
  const lecturesByMember = { "3:12": { lecture: missingLecture, membership } };

  const { response } = await respond({ user: signedInUser, lecturesByMember });

  assert.equal(response.status, 404);
  assert.deepEqual(await response.json(), { error: FILE_MISSING_MESSAGE });
});
