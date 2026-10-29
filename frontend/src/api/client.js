function redirectToLoginIfNeeded() {
  if (window.location.pathname === "/login") return;
  window.location.href = "/login";
}

export async function api(path, options = {}) {
  const headers =
    options.body instanceof FormData ? {} : {"Content-Type": "application/json", ...options.headers};
  const response = await fetch(path, {
    ...options,
    credentials: "include",
    headers,
  });
  if (response.status === 401) {
    redirectToLoginIfNeeded();
    throw new Error("Not logged in");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

export async function apiText(path, options = {}) {
  const response = await fetch(path, {credentials: "include", ...options});
  if (response.status === 401) {
    redirectToLoginIfNeeded();
    throw new Error("Not logged in");
  }
  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`);
  }
  return response.text();
}
