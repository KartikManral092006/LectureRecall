const DEFAULT_RETURN_PATH = "/courses";

export function safeReturnPath(requestedPath) {
  if (typeof requestedPath !== "string") {
    return DEFAULT_RETURN_PATH;
  }
  const isLocalPath =
    requestedPath.startsWith("/") &&
    !requestedPath.startsWith("//") &&
    !requestedPath.includes("\\");
  return isLocalPath ? requestedPath : DEFAULT_RETURN_PATH;
}

export function signInPath(returnPath) {
  return `/sign-in?next=${encodeURIComponent(safeReturnPath(returnPath))}`;
}
