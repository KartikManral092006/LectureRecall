const MESSAGE_SECONDS_TO_LIVE = 3600;
const PROCESSING_MESSAGE =
  "<QueueMessage><MessageText>process-lectures</MessageText></QueueMessage>";

export async function requestLectureProcessing({ queueUrl, fetchFunction = fetch }) {
  if (queueUrl === null) {
    return { started: false };
  }
  const response = await fetchFunction(`${queueUrl}&messagettl=${MESSAGE_SECONDS_TO_LIVE}`, {
    method: "POST",
    headers: { "content-type": "application/xml" },
    body: PROCESSING_MESSAGE,
  });
  if (!response.ok) {
    throw new Error(`Adding the processing message failed with HTTP ${response.status}.`);
  }
  return { started: true };
}

export async function startProcessingWithoutFailing(startProcessing, logError = console.error) {
  try {
    return await startProcessing();
  } catch (error) {
    logError(`Lecture processing was not started: ${error.message}`);
    return { started: false };
  }
}
