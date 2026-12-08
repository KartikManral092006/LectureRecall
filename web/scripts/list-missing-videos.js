import { runScript, withDatabaseClient } from "../lib/database-client.js";
import { listVideosMissingLocally } from "../lib/lecture-uploads.js";
import { readStorageRoot } from "../lib/settings.js";
import { readFileSize } from "../lib/storage.js";

async function main() {
  const storageRoot = readStorageRoot();
  const videoPaths = await withDatabaseClient((client) =>
    listVideosMissingLocally(client, { storageRoot, readFileSize }),
  );
  for (const videoPath of videoPaths) {
    console.log(videoPath);
  }
}

runScript(main);
