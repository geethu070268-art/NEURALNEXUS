// Shared fetch wrapper. Every page calls the backend through this, never fetch() directly.
// Sends/receives JSON, includes the session cookie, and throws {code, message} on non-2xx.
async function api(method, path, body) {
  // TODO(Dev C): implement
  throw new Error("not implemented");
}
