import { courseAccessDependencies } from "@/lib/course-access.js";
import { callAiApiSearch, respondToSearch } from "@/lib/search.js";
import { readAiApiSettings } from "@/lib/settings.js";

export async function POST(request, { params }) {
  const { courseId } = await params;
  return respondToSearch({
    rawCourseId: courseId,
    request,
    ...courseAccessDependencies(),
    searchAiApi: (payload) => callAiApiSearch({ ...readAiApiSettings(), payload }),
  });
}
