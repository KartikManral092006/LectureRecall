export async function postToAiApi({ url, token, path, payload, timeoutMs, fetchFunction = fetch }) {
  const response = await fetchFunction(new URL(path, url), {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!response.ok) {
    throw new Error(`The AI API answered with status ${response.status}.`);
  }
  return response.json();
}

export async function callAiApiOrNull(callAiApi, payload, logError, failureDescription) {
  try {
    return await callAiApi(payload);
  } catch (error) {
    logError(failureDescription, error);
    return null;
  }
}
