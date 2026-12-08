import { respondToCancelUpload, respondToUploadPiece } from "@/lib/lecture-upload-responses.js";
import { lectureUploadDependencies } from "@/lib/management-dependencies.js";

export async function PUT(request, { params }) {
  const { uploadId } = await params;
  return respondToUploadPiece({
    rawUploadId: uploadId,
    request,
    ...lectureUploadDependencies(),
  });
}

export async function DELETE(request, { params }) {
  const { uploadId } = await params;
  return respondToCancelUpload({ rawUploadId: uploadId, ...lectureUploadDependencies() });
}
