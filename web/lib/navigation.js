const DEFAULT_RETURN_PATH = "/courses";
const CHECK_ORIGIN = "http://lecturerecall.invalid";

export function safeReturnPath(requestedPath) {
  if (typeof requestedPath !== "string" || !requestedPath.startsWith("/")) {
    return DEFAULT_RETURN_PATH;
  }
  const resolved = new URL(requestedPath, CHECK_ORIGIN);
  if (resolved.origin !== CHECK_ORIGIN) {
    return DEFAULT_RETURN_PATH;
  }
  return `${resolved.pathname}${resolved.search}${resolved.hash}`;
}

export function signInPath(returnPath) {
  return `/sign-in?next=${encodeURIComponent(safeReturnPath(returnPath))}`;
}
