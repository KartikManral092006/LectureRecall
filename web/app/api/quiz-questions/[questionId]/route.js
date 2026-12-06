import { getCurrentUser } from "@/lib/current-user.js";
import { getDatabase } from "@/lib/database.js";
import {
  deleteQuizQuestion,
  findQuizQuestionForTeacher,
  parseQuizQuestionUpdate,
  respondToReviewDelete,
  respondToReviewUpdate,
  saveQuizQuestionEdit,
  saveQuizQuestionStatus,
} from "@/lib/study-review.js";

function findQuizQuestion(userId, questionId) {
  return findQuizQuestionForTeacher(getDatabase(), userId, questionId);
}

export async function PATCH(request, { params }) {
  const { questionId } = await params;
  return respondToReviewUpdate({
    rawItemId: questionId,
    request,
    getCurrentUser,
    findItem: findQuizQuestion,
    parseUpdate: parseQuizQuestionUpdate,
    saveStatus: (id, status) => saveQuizQuestionStatus(getDatabase(), id, status),
    saveEdit: (id, userId, fields) => saveQuizQuestionEdit(getDatabase(), id, userId, fields),
  });
}

export async function DELETE(request, { params }) {
  const { questionId } = await params;
  return respondToReviewDelete({
    rawItemId: questionId,
    getCurrentUser,
    findItem: findQuizQuestion,
    deleteItem: (id) => deleteQuizQuestion(getDatabase(), id),
  });
}
