import { callAiApiAnswer, respondToAnswer } from "@/lib/answers.js";
import { courseAccessDependencies } from "@/lib/course-access.js";
import { readAiApiSettings } from "@/lib/settings.js";

export async function POST(request, { params }) {
  const { courseId } = await params;
  return respondToAnswer({
    rawCourseId: courseId,
    request,
    ...courseAccessDependencies(),
    answerAiApi: (payload) => callAiApiAnswer({ ...readAiApiSettings(), payload }),
  });
}
