export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.method && !["GET", "HEAD"].includes(init.method)) {
    headers.set("X-Jarvis-Panel", "1");
  }
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(new URL("./api/v1/" + path, document.baseURI), {
    ...init, headers, credentials: "same-origin", redirect: "error",
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data: { detail?: string | { loc?: string[]; msg?: string }[] } = await response.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail)) {
        message = data.detail.map(item => [item.loc?.join("."), item.msg].filter(Boolean).join(": ")).join("; ");
      }
    } catch { /* Non-JSON proxy response. */ }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const errorMessage = (error: unknown) => error instanceof Error ? error.message : "Unexpected error";
