const MANAGEMENT_RESOURCE = "https://management.azure.com/";
const IDENTITY_API_VERSION = "2019-08-01";
const JOBS_API_VERSION = "2024-03-01";

async function readManagedIdentityToken(environment, fetchFunction) {
  const endpoint = environment.IDENTITY_ENDPOINT;
  const identityHeader = environment.IDENTITY_HEADER;
  if (!endpoint || !identityHeader) {
    throw new Error("This app has no managed identity, so it cannot start the processing job.");
  }
  const tokenUrl =
    `${endpoint}?resource=${encodeURIComponent(MANAGEMENT_RESOURCE)}` +
    `&api-version=${IDENTITY_API_VERSION}`;
  const response = await fetchFunction(tokenUrl, {
    headers: { "X-IDENTITY-HEADER": identityHeader },
  });
  if (!response.ok) {
    throw new Error(`The managed identity token request failed with HTTP ${response.status}.`);
  }
  const body = await response.json();
  return body.access_token;
}

export async function startProcessingJob({
  jobResourceId,
  environment = process.env,
  fetchFunction = fetch,
}) {
  if (jobResourceId === null) {
    return { started: false };
  }
  const token = await readManagedIdentityToken(environment, fetchFunction);
  const startUrl = `https://management.azure.com${jobResourceId}/start?api-version=${JOBS_API_VERSION}`;
  const response = await fetchFunction(startUrl, {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: "{}",
  });
  if (!response.ok) {
    throw new Error(`Starting the processing job failed with HTTP ${response.status}.`);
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
