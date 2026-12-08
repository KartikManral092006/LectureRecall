import { open } from "node:fs/promises";
import { parseRangeHeader } from "./byte-range.js";
import { readFileSize } from "./storage.js";

export const FILE_MISSING_MESSAGE = "The video file is missing from storage.";
export const READ_PIECE_BYTES = 256 * 1024;

const COMMON_HEADERS = {
  "Accept-Ranges": "bytes",
  "Cache-Control": "private, no-store",
  "X-Content-Type-Options": "nosniff",
};

function byteSpanFor(range, fileSize) {
  if (range.kind === "partial") {
    return { status: 206, start: range.start, end: range.end };
  }
  return { status: 200, start: 0, end: fileSize - 1 };
}

function unsatisfiableRangeResponse(fileSize) {
  return new Response(null, {
    status: 416,
    headers: { ...COMMON_HEADERS, "Content-Range": `bytes */${fileSize}` },
  });
}

export function streamFileRange(absolutePath, start, end) {
  let file = null;
  let position = start;
  async function closeFile() {
    const openFile = file;
    file = null;
    await openFile?.close();
  }
  return new ReadableStream({
    async start() {
      file = await open(absolutePath, "r");
    },
    async pull(controller) {
      const length = Math.min(READ_PIECE_BYTES, end - position + 1);
      const buffer = Buffer.alloc(length);
      const { bytesRead } = await file.read(buffer, 0, length, position);
      position += bytesRead;
      if (bytesRead > 0) {
        controller.enqueue(new Uint8Array(buffer.buffer, buffer.byteOffset, bytesRead));
      }
      if (bytesRead === 0 || position > end) {
        await closeFile();
        controller.close();
      }
    },
    async cancel() {
      await closeFile();
    },
  });
}

export async function createFileResponse({ absolutePath, contentType, rangeHeader, includeBody }) {
  const fileSize = await readFileSize(absolutePath);
  if (fileSize === null) {
    return Response.json({ error: FILE_MISSING_MESSAGE }, { status: 404 });
  }
  const range = parseRangeHeader(rangeHeader, fileSize);
  if (range.kind === "unsatisfiable") {
    return unsatisfiableRangeResponse(fileSize);
  }
  const { status, start, end } = byteSpanFor(range, fileSize);
  const headers = {
    ...COMMON_HEADERS,
    "Content-Type": contentType,
    "Content-Length": String(fileSize === 0 ? 0 : end - start + 1),
  };
  if (status === 206) {
    headers["Content-Range"] = `bytes ${start}-${end}/${fileSize}`;
  }
  const sendBody = includeBody && fileSize > 0;
  const body = sendBody ? streamFileRange(absolutePath, start, end) : null;
  return new Response(body, { status, headers });
}
