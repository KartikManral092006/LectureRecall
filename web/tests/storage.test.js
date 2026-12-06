import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, readdir, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { copyIntoStorage, readFileSize, resolveStoragePath } from "../lib/storage.js";

async function makeFolder(testContext) {
  const folder = await mkdtemp(path.join(os.tmpdir(), "lecturerecall-storage-"));
  testContext.after(() => rm(folder, { recursive: true, force: true }));
  return folder;
}

test("resolveStoragePath returns an absolute path when the path is inside the storage root", () => {
  assert.equal(
    resolveStoragePath("/srv/storage", "courses/CS-OS/lecture-001/video.mp4"),
    "/srv/storage/courses/CS-OS/lecture-001/video.mp4",
  );
});

test("resolveStoragePath refuses the path when it leaves the storage root", () => {
  for (const relativePath of ["../secret.mp4", "courses/../../secret.mp4", "/etc/passwd", ""]) {
    assert.throws(
      () => resolveStoragePath("/srv/storage", relativePath),
      /points outside STORAGE_ROOT/,
      `expected "${relativePath}" to be refused`,
    );
  }
});

test("resolveStoragePath refuses a sibling folder when its name starts like the root", () => {
  assert.throws(
    () => resolveStoragePath("/srv/storage", "../storage-other/video.mp4"),
    /points outside STORAGE_ROOT/,
  );
});

test("readFileSize returns the size in bytes when the file exists", async (testContext) => {
  const folder = await makeFolder(testContext);
  const filePath = path.join(folder, "video.mp4");
  await writeFile(filePath, "12345");

  assert.equal(await readFileSize(filePath), 5);
});

test("readFileSize returns null when the path is missing or a folder", async (testContext) => {
  const folder = await makeFolder(testContext);
  await mkdir(path.join(folder, "a-folder"));

  assert.equal(await readFileSize(path.join(folder, "missing.mp4")), null);
  assert.equal(await readFileSize(path.join(folder, "a-folder")), null);
});

test("copyIntoStorage creates missing folders and leaves no partial file when copying", async (testContext) => {
  const folder = await makeFolder(testContext);
  const sourcePath = path.join(folder, "source.mp4");
  await writeFile(sourcePath, "video bytes");
  const destinationPath = path.join(folder, "storage/courses/CS-OS/lecture-001/video.mp4");

  await copyIntoStorage(sourcePath, destinationPath);

  assert.equal(await readFile(destinationPath, "utf8"), "video bytes");
  assert.deepEqual(await readdir(path.dirname(destinationPath)), ["video.mp4"]);
});

test("copyIntoStorage leaves no partial file when the source cannot be read", async (testContext) => {
  const folder = await makeFolder(testContext);
  const destinationPath = path.join(folder, "storage/video.mp4");

  await assert.rejects(copyIntoStorage(path.join(folder, "missing.mp4"), destinationPath), {
    code: "ENOENT",
  });
  assert.deepEqual(await readdir(path.dirname(destinationPath)), []);
});
