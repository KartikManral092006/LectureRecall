import { lectureAccessDependencies } from "@/lib/course-access.js";
import { respondWithLectureVideo } from "@/lib/lecture-video.js";
import { readStorageRoot } from "@/lib/settings.js";

export async function GET(request, { params }) {
  const { lectureId } = await params;
  return respondWithLectureVideo({
    request,
    rawLectureId: lectureId,
    storageRoot: readStorageRoot(),
    ...lectureAccessDependencies(),
  });
}
