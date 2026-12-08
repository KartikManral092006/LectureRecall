import { getCurrentUser } from "@/lib/current-user.js";
import { getDatabase } from "@/lib/database.js";
import { enqueueGenerationJobs, respondToGenerate } from "@/lib/generation.js";
import { findLectureForMember } from "@/lib/lectures.js";
import { startLectureProcessing } from "@/lib/management-dependencies.js";

export async function POST(request, { params }) {
  const { lectureId } = await params;
  return respondToGenerate({
    rawLectureId: lectureId,
    request,
    getCurrentUser,
    findLectureForMember: (userId, id) => findLectureForMember(getDatabase(), userId, id),
    enqueueJobs: (id) => enqueueGenerationJobs(getDatabase(), id),
    startProcessing: startLectureProcessing,
  });
}
