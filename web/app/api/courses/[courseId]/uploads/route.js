import { respondToStartUpload } from "@/lib/lecture-upload-responses.js";
import { lectureUploadDependencies } from "@/lib/management-dependencies.js";

export async function POST(request, { params }) {
  const { courseId } = await params;
  return respondToStartUpload({
    rawCourseId: courseId,
    request,
    ...lectureUploadDependencies(),
  });
}
