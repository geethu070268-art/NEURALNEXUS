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
  const errorData = data?.error || data;

  throw {
    code: errorData?.code || response.status,
    message: errorData?.message || "Something went wrong. Please try again."
  };
} 

  return data;
}
