const PIECE_ATTEMPTS = 3;
const RETRY_WAIT_MILLISECONDS = 2000;
const CONNECTION_LOST_MESSAGE =
  "The connection dropped. Choose the same file and press Upload again to continue where it " +
  "stopped.";

function wait(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

export function readVideoDuration(file) {
  return new Promise((resolve) => {
    const video = document.createElement("video");
    const url = URL.createObjectURL(file);
    function finish(duration) {
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(duration) && duration > 0 ? duration : null);
    }
    video.preload = "metadata";
    video.onloadedmetadata = () => finish(video.duration);
    video.onerror = () => finish(null);
    video.src = url;
  });
}

export async function sendJson(url, method, body) {
  try {
    const response = await fetch(url, {
      method,
      headers: { "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    return { ok: response.ok, data };
  } catch {
    return { ok: false, data: {} };
  }
}

async function sendPieceOnce(uploadId, offset, piece) {
  try {
    const response = await fetch(`/api/uploads/${uploadId}?offset=${offset}`, {
      method: "PUT",
      headers: { "content-type": "application/octet-stream" },
      body: piece,
    });
    const data = await response.json().catch(() => ({}));
    if (response.ok || (response.status === 409 && Number.isSafeInteger(data.receivedBytes))) {
      return { ok: true, receivedBytes: data.receivedBytes };
    }
    return { ok: false, retry: response.status >= 500, error: data.error };
  } catch {
    return { ok: false, retry: true };
  }
}

async function sendPiece(uploadId, offset, piece) {
  for (let attempt = 1; attempt <= PIECE_ATTEMPTS; attempt += 1) {
    const result = await sendPieceOnce(uploadId, offset, piece);
    if (result.ok || !result.retry) {
      return result;
    }
    await wait(attempt * RETRY_WAIT_MILLISECONDS);
  }
  return { ok: false, error: CONNECTION_LOST_MESSAGE };
}

export async function uploadPieces({ file, uploadId, receivedBytes, pieceBytes, onProgress }) {
  let offset = receivedBytes;
  while (offset < file.size) {
    const result = await sendPiece(uploadId, offset, file.slice(offset, offset + pieceBytes));
    if (!result.ok) {
      return { ok: false, error: result.error ?? CONNECTION_LOST_MESSAGE };
    }
    offset = result.receivedBytes;
    onProgress(offset);
  }
  return { ok: true };
}
