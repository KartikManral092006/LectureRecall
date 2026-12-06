import { getCurrentUser } from "@/lib/current-user.js";
import { getDatabase } from "@/lib/database.js";
import { respondToReviewDelete, respondToReviewUpdate } from "@/lib/study-review.js";
import {
  deleteNote,
  findNoteForTeacher,
  saveNoteEdit,
  saveNoteStatus,
} from "@/lib/study-review-store.js";
import { parseNoteUpdate } from "@/lib/study-review-updates.js";

function findNote(userId, noteId) {
  return findNoteForTeacher(getDatabase(), userId, noteId);
}

export async function PATCH(request, { params }) {
  const { noteId } = await params;
  return respondToReviewUpdate({
    rawItemId: noteId,
    request,
    getCurrentUser,
    findItem: findNote,
    parseUpdate: parseNoteUpdate,
    saveStatus: (id, status) => saveNoteStatus(getDatabase(), id, status),
    saveEdit: (id, userId, fields) => saveNoteEdit(getDatabase(), id, userId, fields),
  });
}

export async function DELETE(request, { params }) {
  const { noteId } = await params;
  return respondToReviewDelete({
    rawItemId: noteId,
    getCurrentUser,
    findItem: findNote,
    deleteItem: (id) => deleteNote(getDatabase(), id),
  });
}
