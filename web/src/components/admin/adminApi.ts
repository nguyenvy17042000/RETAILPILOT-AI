import { ApiError, getAccessToken } from "../../lib/api";

export const ADMIN_KEY_STORAGE = "rp_admin_key";

export async function adminFetch<T>(
  path: string,
  adminKey: string,
  method = "GET",
  body?: unknown
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (adminKey) {
    headers["X-Admin-Key"] = adminKey;
  }
  const token = getAccessToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const res = await fetch(path, {
    method,
    headers,
    credentials: "include",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }
  if (!res.ok) {
    const detail =
      parsed && typeof parsed === "object" && "detail" in parsed && typeof parsed.detail === "string"
        ? parsed.detail
        : "Không có quyền truy cập quản trị.";
    throw new ApiError(res.status, detail);
  }
  return parsed as T;
}
