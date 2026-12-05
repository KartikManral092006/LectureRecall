import { accessDeniedResponse, checkLectureAccess } from "./access.js";
import { createFileResponse } from "./file-response.js";
import { videoContentType } from "./lectures.js";
import { resolveStoragePath } from "./storage.js";

export async function respondWithLectureVideo({
  request,
  rawLectureId,
  storageRoot,
  getCurrentUser,
  findLectureForMember,
}) {
  const access = await checkLectureAccess(rawLectureId, { getCurrentUser, findLectureForMember });
  if (!access.allowed) {
    return accessDeniedResponse(access);
  }
  const { videoPath } = access.lecture;
  return createFileResponse({
    absolutePath: resolveStoragePath(storageRoot, videoPath),
    contentType: videoContentType(videoPath),
    rangeHeader: request.headers.get("range"),
    includeBody: request.method !== "HEAD",
  });
}
