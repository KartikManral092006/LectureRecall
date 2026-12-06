import { SIGN_IN_REQUIRED_MESSAGE, parseDatabaseId } from "./access.js";
import { readJsonBody } from "./json-body.js";

export const ITEM_NOT_AVAILABLE_MESSAGE =
  "This item does not exist, or you are not a teacher of its course.";

const NO_STORE = { "cache-control": "private, no-store" };

async function findItemForSignedInTeacher({ rawItemId, getCurrentUser, findItem }) {
  const user = await getCurrentUser();
  if (!user) {
    return { refusal: Response.json({ error: SIGN_IN_REQUIRED_MESSAGE }, { status: 401 }) };
  }
  const itemId = parseDatabaseId(rawItemId);
  const item = itemId === null ? null : await findItem(user.id, itemId);
  if (item === null) {
    return { refusal: Response.json({ error: ITEM_NOT_AVAILABLE_MESSAGE }, { status: 403 }) };
  }
  return { user, item };
}

export async function respondToReviewUpdate({
  rawItemId,
  request,
  getCurrentUser,
  findItem,
  parseUpdate,
  saveStatus,
  saveEdit,
}) {
  const { refusal, user, item } = await findItemForSignedInTeacher({
    rawItemId,
    getCurrentUser,
    findItem,
  });
  if (refusal) {
    return refusal;
  }
  const update = parseUpdate(await readJsonBody(request));
  if (!update.ok) {
    return Response.json({ error: update.message }, { status: 400 });
  }
  if (update.kind === "status") {
    await saveStatus(item.id, update.status);
  } else {
    await saveEdit(item.id, user.id, update.fields);
  }
  return Response.json({ id: item.id, updated: update.kind }, { headers: NO_STORE });
}

export async function respondToReviewDelete({ rawItemId, getCurrentUser, findItem, deleteItem }) {
  const { refusal, item } = await findItemForSignedInTeacher({
    rawItemId,
    getCurrentUser,
    findItem,
  });
  if (refusal) {
    return refusal;
  }
  await deleteItem(item.id);
  return Response.json({ id: item.id, deleted: true }, { headers: NO_STORE });
}
