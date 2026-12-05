import assert from "node:assert/strict";
import { test } from "node:test";
import { safeReturnPath, signInPath } from "../lib/navigation.js";

test("safeReturnPath keeps a path inside the app", () => {
  assert.equal(safeReturnPath("/courses/7?t=10"), "/courses/7?t=10");
});

test("safeReturnPath falls back to my courses for anything that could leave the app", () => {
  for (const requestedPath of [
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "courses",
    "",
    undefined,
    ["/courses"],
  ]) {
    assert.equal(safeReturnPath(requestedPath), "/courses", `for ${String(requestedPath)}`);
  }
});

test("signInPath encodes the return path", () => {
  assert.equal(signInPath("/courses/7?t=10"), "/sign-in?next=%2Fcourses%2F7%3Ft%3D10");
});

test("signInPath never carries an outside address", () => {
  assert.equal(signInPath("https://evil.example"), "/sign-in?next=%2Fcourses");
});
