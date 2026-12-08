import {
  accessDeniedResponse,
  canManageCourse,
  checkCourseAccess,
  parseDatabaseId,
  SIGN_IN_REQUIRED_MESSAGE,
} from "./access.js";
import { readJsonBody } from "./json-body.js";
import {
  checkPiece,
  looksLikeVideo,
  parsePieceOffset,
  readUploadRequest,
  UPLOAD_PIECE_BYTES,
  uploadPartialPath,
  VIDEO_SIGNATURE_BYTES,
} from "./lecture-uploads.js";
import { lectureVideoPath } from "./lectures.js";
import { resolveStoragePath } from "./storage.js";

const UNIQUE_VIOLATION = "23505";
const NO_STORE = { "cache-control": "private, no-store" };

export const NOT_A_TEACHER_TO_UPLOAD_MESSAGE = "Only a teacher of this course can upload lectures.";
export const UPLOAD_NOT_AVAILABLE_MESSAGE =
  "This upload does not exist, or you are not a teacher of its course.";
export const UPLOAD_INCOMPLETE_MESSAGE =
  "The upload is not complete yet. Choose the same file again to continue it.";
export const UPLOAD_ENDED_MESSAGE =
  "This upload was cancelled or replaced by another one while this piece arrived.";
export const NOT_A_VIDEO_MESSAGE =
  "This file does not look like an .mp4 or .webm video. Cancel the upload and choose another file.";

function jsonResponse(body, status) {
  return Response.json(body, { status, headers: NO_STORE });
}

function errorResponse(message, status) {
  return jsonResponse({ error: message }, status);
}

function partialFilePath(storageRoot, uploadId) {
  return resolveStoragePath(storageRoot, uploadPartialPath(uploadId));
}

async function readReceivedBytes(files, storageRoot, uploadId) {
  return (await files.readFileSize(partialFilePath(storageRoot, uploadId))) ?? 0;
}

export async function respondToStartUpload({
  rawCourseId,
  request,
  getCurrentUser,
  findMembership,
  store,
  files,
  storageRoot,
}) {
  const access = await checkCourseAccess(rawCourseId, { getCurrentUser, findMembership });
  if (!access.allowed) {
    return accessDeniedResponse(access);
  }
  if (!canManageCourse(access.membership)) {
    return errorResponse(NOT_A_TEACHER_TO_UPLOAD_MESSAGE, 403);
  }
  const form = readUploadRequest(await readJsonBody(request));
  if (!form.ok) {
    return errorResponse(form.message, 400);
  }
  const started = await store.startOrResumeUpload({
    courseId: access.membership.courseId,
    userId: access.user.id,
    upload: form.upload,
  });
  if (started.conflict) {
    return errorResponse(started.conflict, 409);
  }
  if (started.replacedUploadId !== null) {
    await files.removeStoredFile(partialFilePath(storageRoot, started.replacedUploadId));
  }
  const receivedBytes = await readReceivedBytes(files, storageRoot, started.uploadId);
  return jsonResponse(
    { uploadId: started.uploadId, receivedBytes, pieceBytes: UPLOAD_PIECE_BYTES },
    200,
  );
}

async function findTeacherUpload(rawUploadId, { getCurrentUser, store }) {
  const user = await getCurrentUser();
  if (!user) {
    return { found: false, response: errorResponse(SIGN_IN_REQUIRED_MESSAGE, 401) };
  }
  const uploadId = parseDatabaseId(rawUploadId);
  const upload = uploadId === null ? null : await store.findUploadForTeacher(user.id, uploadId);
  if (upload === null) {
    return { found: false, response: errorResponse(UPLOAD_NOT_AVAILABLE_MESSAGE, 403) };
  }
  return { found: true, upload, user };
}

function declaredPieceBytes(request) {
  const header = request.headers.get("content-length");
  return header !== null && /^\d{1,10}$/.test(header) ? Number(header) : null;
}

export async function respondToUploadPiece({
  rawUploadId,
  request,
  getCurrentUser,
  store,
  files,
  storageRoot,
}) {
  const lookup = await findTeacherUpload(rawUploadId, { getCurrentUser, store });
  if (!lookup.found) {
    return lookup.response;
  }
  const { upload } = lookup;
  const offset = parsePieceOffset(new URL(request.url).searchParams.get("offset"));
  const pieceBytes = declaredPieceBytes(request);
  if (offset === null || pieceBytes === null) {
    return errorResponse("Send each piece with its offset and its length.", 400);
  }
  const receivedBytes = await readReceivedBytes(files, storageRoot, upload.id);
  const check = checkPiece({ offset, pieceBytes, receivedBytes, sizeBytes: upload.sizeBytes });
  if (!check.ok) {
    return jsonResponse({ error: check.message, receivedBytes }, check.status);
  }
  const piece = Buffer.from(await request.arrayBuffer());
  if (piece.length !== pieceBytes) {
    return jsonResponse(
      { error: "The piece arrived incomplete. Send it again.", receivedBytes },
      400,
    );
  }
  const partialPath = partialFilePath(storageRoot, upload.id);
  await files.appendToFile(partialPath, piece);
  if ((await store.findUploadForTeacher(lookup.user.id, upload.id)) === null) {
    await files.removeStoredFile(partialPath);
    return errorResponse(UPLOAD_ENDED_MESSAGE, 410);
  }
  return jsonResponse({ receivedBytes: receivedBytes + piece.length }, 200);
}

export async function respondToFinishUpload({
  rawUploadId,
  getCurrentUser,
  store,
  files,
  storageRoot,
  startProcessing = async () => ({ started: false }),
}) {
  const lookup = await findTeacherUpload(rawUploadId, { getCurrentUser, store });
  if (!lookup.found) {
    return lookup.response;
  }
  const { upload } = lookup;
  const partialPath = partialFilePath(storageRoot, upload.id);
  if ((await files.readFileSize(partialPath)) !== upload.sizeBytes) {
    return errorResponse(UPLOAD_INCOMPLETE_MESSAGE, 409);
  }
  if (
    !looksLikeVideo(
      await files.readFirstBytes(partialPath, VIDEO_SIGNATURE_BYTES),
      upload.extension,
    )
  ) {
    return errorResponse(NOT_A_VIDEO_MESSAGE, 400);
  }
  const videoPath = lectureVideoPath(upload.courseCode, upload.lectureNumber, upload.extension);
  const finalPath = resolveStoragePath(storageRoot, videoPath);
  try {
    const lectureId = await store.finishUploadAsLecture({
      upload,
      videoPath,
      moveVideo: () => files.moveWithinStorage(partialPath, finalPath),
    });
    const processing = await startProcessing();
    return jsonResponse({ lectureId, processingStarted: processing.started }, 201);
  } catch (error) {
    if (error.code === UNIQUE_VIOLATION) {
      return errorResponse(`Lecture ${upload.lectureNumber} already exists in this course.`, 409);
    }
    throw error;
  }
}

export async function respondToCancelUpload({
  rawUploadId,
  getCurrentUser,
  store,
  files,
  storageRoot,
}) {
  const lookup = await findTeacherUpload(rawUploadId, { getCurrentUser, store });
  if (!lookup.found) {
    return lookup.response;
  }
  await store.deleteUpload(lookup.upload.id);
  await files.removeStoredFile(partialFilePath(storageRoot, lookup.upload.id));
  return new Response(null, { status: 204, headers: NO_STORE });
}
