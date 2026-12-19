// Thin fetch wrapper: bearer token, idempotency keys on every POST, 401 -> sign out.

const KEY = "campus.token";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

let onUnauthorised: () => void = () => {};
export const setUnauthorisedHandler = (fn: () => void) => {
  onUnauthorised = fn;
};

export const getToken = () => localStorage.getItem(KEY);
export const setToken = (t: string | null) =>
  t ? localStorage.setItem(KEY, t) : localStorage.removeItem(KEY);

function uuid(): string {
  if (crypto.randomUUID) return crypto.randomUUID();
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
}

function detailOf(body: unknown, fallback: string): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg);
  return fallback;
}

export async function api<T = unknown>(
  method: "GET" | "POST" | "PUT",
  path: string,
  body?: unknown,
  opts: { key?: string; auth?: boolean } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = getToken();
  if (token && opts.auth !== false) headers.Authorization = `Bearer ${token}`;
  if (method === "POST") headers["Idempotency-Key"] = opts.key ?? uuid();
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "offline");
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  // The service worker answers 503 "offline" when it has no saved copy: treat it as no network.
  if (res.status === 503 && (data as { detail?: string } | null)?.detail === "offline") {
    throw new ApiError(0, "offline");
  }
  if (!res.ok) {
    if (res.status === 401 && token && opts.auth !== false) onUnauthorised();
    throw new ApiError(res.status, detailOf(data, res.statusText));
  }
  return data as T;
}

/** Fetch a protected file (PDF, photo) with the bearer token and return an object URL. */
export async function fileUrl(path: string): Promise<string> {
  const token = getToken();
  let res: Response;
  try {
    res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  } catch {
    throw new ApiError(0, "offline");
  }
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  return URL.createObjectURL(await res.blob());
}

export async function upload<T>(path: string, form: FormData): Promise<T> {
  const token = getToken();
  let res: Response;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });
  } catch {
    throw new ApiError(0, "offline");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, detailOf(data, res.statusText));
  return data as T;
}

export const get = <T,>(path: string) => api<T>("GET", path);
export const post = <T,>(path: string, body?: unknown, key?: string) =>
  api<T>("POST", path, body ?? {}, { key });
