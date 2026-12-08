import { respondToFinishUpload } from "@/lib/lecture-upload-responses.js";
import { lectureUploadDependencies } from "@/lib/management-dependencies.js";

export async function POST(request, { params }) {
  const { uploadId } = await params;
  return respondToFinishUpload({ rawUploadId: uploadId, ...lectureUploadDependencies() });
}
