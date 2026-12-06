import {
  findAnswerForMember,
  respondToFeedback,
  saveAnswerFeedback,
} from "@/lib/answer-feedback.js";
import { getCurrentUser } from "@/lib/current-user.js";
import { getDatabase } from "@/lib/database.js";

export async function POST(request, { params }) {
  const { answerId } = await params;
  return respondToFeedback({
    rawAnswerId: answerId,
    request,
    getCurrentUser,
    findAnswer: (userId, id) => findAnswerForMember(getDatabase(), userId, id),
    saveFeedback: (id, userId, rating) => saveAnswerFeedback(getDatabase(), id, userId, rating),
  });
}
