import pg from "pg";
import { readDatabaseUrl } from "./settings.js";

export async function withDatabaseClient(work) {
  const client = new pg.Client({ connectionString: readDatabaseUrl() });
  await client.connect();
  try {
    return await work(client);
  } finally {
    await client.end();
  }
}

export function runScript(main) {
  main().catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
