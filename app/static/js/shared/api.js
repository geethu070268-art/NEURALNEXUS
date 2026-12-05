// Shared fetch wrapper for all frontend API requests.
async function api(method, path, body) {
  const options = {
    method: method.toUpperCase(),
    credentials: "same-origin",
    headers: {
      "Accept": "application/json"
    }
  };

  // Send JSON only when a request body is provided.
  if (body !== undefined && body !== null) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  let response;

  try {
    response = await fetch(path, options);
  } catch (error) {
    throw {
      code: "NETWORK_ERROR",
      message: "Unable to connect to the server. Please try again."
    };
  }

  // Read the response.
  const text = await response.text();
  let data = null;

  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  // Handle unsuccessful responses consistently.
  if (!response.ok) {
    // API errors use {error: {code, message, ...details}}. Accept the flat
    // shape too so older endpoints remain compatible.
    const errorBody = data?.error && typeof data.error === "object" ? data.error : data;
    throw {
      code: errorBody?.code || response.status,
      message: errorBody?.message || "Something went wrong. Please try again.",
      status: response.status,
      details: errorBody || {}
    };
  }

  return data;
}
