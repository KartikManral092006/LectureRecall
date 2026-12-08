import { respondToCreateCourse } from "@/lib/course-management.js";
import { courseCreationDependencies } from "@/lib/management-dependencies.js";

export async function POST(request) {
  return respondToCreateCourse({ request, ...courseCreationDependencies() });
}
