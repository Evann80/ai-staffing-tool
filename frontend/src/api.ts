/** A write conflicted with the current plan. The workspace needs a fresh read. */
export class ConflictError extends Error {}

/** Paths start with a slash. A provided JSON body means POST. */
export async function api<T>(userId: number, path: string, body?: unknown): Promise<T> {
  const headers = new Headers();
  if (userId) headers.set("X-User-Id", String(userId));
  if (body !== undefined) headers.set("Content-Type", "application/json");
  const response = await fetch("/api" + path, {
    headers,
    method: body === undefined ? "GET" : "POST",
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    const detail = error?.detail;
    if (response.status === 409 && typeof detail === "string") throw new ConflictError(detail);
    if (typeof detail === "string") throw new Error(detail);
    if (Array.isArray(detail)) {
      throw new Error(detail.map((item) => item.loc.slice(1).join(" ") + ": " + item.msg).join(". "));
    }
    throw new Error("Cannot reach the staffing service. Please try again.");
  }
  return response.json();
}
