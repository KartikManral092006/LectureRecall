import assert from "node:assert/strict";
import { test } from "node:test";
import { safeReturnPath, signInPath } from "../lib/navigation.js";

test("safeReturnPath keeps the path when it stays inside the app", () => {
  assert.equal(safeReturnPath("/courses/7?t=10"), "/courses/7?t=10");
  assert.equal(safeReturnPath("/lectures/3#notes"), "/lectures/3#notes");
});

test("safeReturnPath falls back to my courses when the path could leave the app", () => {
  for (const requestedPath of [
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "/\t/evil.example",
    "/\n/evil.example",
    "/\r\n/evil.example",
    "courses",
    "",
    undefined,
    ["/courses"],
  ]) {
    assert.equal(safeReturnPath(requestedPath), "/courses", `for ${JSON.stringify(requestedPath)}`);
  }
});

test("safeReturnPath returns the browser's reading of the path when it has hidden characters", () => {
  assert.equal(safeReturnPath("/cour\tses/7"), "/courses/7");
});

test("signInPath encodes the return path when it is inside the app", () => {
  assert.equal(signInPath("/courses/7?t=10"), "/sign-in?next=%2Fcourses%2F7%3Ft%3D10");
});

test("signInPath carries my courses when given an outside address", () => {
  assert.equal(signInPath("https://evil.example"), "/sign-in?next=%2Fcourses");
});
