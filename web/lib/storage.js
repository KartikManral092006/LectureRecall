import { constants as fileSystemConstants } from "node:fs";
import { copyFile, mkdir, rename, rm, stat } from "node:fs/promises";
import path from "node:path";

export function resolveStoragePath(storageRoot, relativePath) {
  const root = path.resolve(storageRoot);
  const absolutePath = path.resolve(root, relativePath);
  if (!absolutePath.startsWith(root + path.sep)) {
    throw new Error(`Storage path "${relativePath}" points outside STORAGE_ROOT.`);
  }
  return absolutePath;
}

export async function readFileSize(filePath) {
  try {
    const details = await stat(filePath);
    return details.isFile() ? details.size : null;
  } catch (error) {
    if (error.code === "ENOENT") {
      return null;
    }
    throw error;
  }
}

export async function copyIntoStorage(sourcePath, destinationPath) {
  await mkdir(path.dirname(destinationPath), { recursive: true });
  const partialPath = `${destinationPath}.partial`;
  try {
    await copyFile(sourcePath, partialPath, fileSystemConstants.COPYFILE_FICLONE);
    await rename(partialPath, destinationPath);
  } catch (error) {
    await rm(partialPath, { force: true });
    throw error;
  }
}

export async function removeStoredFile(absolutePath) {
  await rm(absolutePath, { force: true });
}
