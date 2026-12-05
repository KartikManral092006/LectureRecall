const SINGLE_BYTE_RANGE_PATTERN = /^bytes=(\d*)-(\d*)$/i;

const WHOLE_FILE = { kind: "whole_file" };
const UNSATISFIABLE = { kind: "unsatisfiable" };

export function parseRangeHeader(rangeHeader, fileSize) {
  if (typeof rangeHeader !== "string") {
    return WHOLE_FILE;
  }
  const match = SINGLE_BYTE_RANGE_PATTERN.exec(rangeHeader.trim());
  if (!match) {
    return WHOLE_FILE;
  }
  const [, firstByteText, lastByteText] = match;
  if (firstByteText === "") {
    return rangeAtEnd(lastByteText, fileSize);
  }
  return rangeFromStart(Number(firstByteText), lastByteText, fileSize);
}

function rangeAtEnd(lengthText, fileSize) {
  if (lengthText === "") {
    return WHOLE_FILE;
  }
  const length = Number(lengthText);
  if (length === 0 || fileSize === 0) {
    return UNSATISFIABLE;
  }
  return { kind: "partial", start: Math.max(0, fileSize - length), end: fileSize - 1 };
}

function rangeFromStart(start, lastByteText, fileSize) {
  const hasLastByte = lastByteText !== "";
  if (hasLastByte && Number(lastByteText) < start) {
    return WHOLE_FILE;
  }
  if (start >= fileSize) {
    return UNSATISFIABLE;
  }
  const end = hasLastByte ? Math.min(Number(lastByteText), fileSize - 1) : fileSize - 1;
  return { kind: "partial", start, end };
}
