// Thin client for the local API. Every state-changing request carries the
// client header the server requires.

const HEADER = { "X-Intake-Client": "1" };

export class ApiError extends Error {
  constructor(status, body) {
    const error = body && body.error;
    super((error && error.message) || (body && body.detail) || `Request failed (${status})`);
    this.status = status;
    this.body = body;
    this.code = error && error.code;
  }
}

async function parse(response) {
  const type = response.headers.get("content-type") || "";
  const body = type.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) throw new ApiError(response.status, typeof body === "object" ? body : null);
  return body;
}

export async function get(path) {
  return parse(await fetch(path, { headers: { Accept: "application/json" } }));
}

export async function postJson(path, payload, method = "POST") {
  return parse(
    await fetch(path, {
      method,
      headers: { ...HEADER, "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(payload ?? {}),
    }),
  );
}

/** Review events answer 409 with a body when the engine rejected the event. */
export async function postEvent(batchId, payload) {
  const response = await fetch(`/api/batches/${encodeURIComponent(batchId)}/events`, {
    method: "POST",
    headers: { ...HEADER, "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await response.json().catch(() => null);
  if (response.ok || (response.status === 409 && body && body.outcome)) return body;
  throw new ApiError(response.status, body);
}

export async function upload(formData) {
  return parse(await fetch("/api/batches", { method: "POST", headers: HEADER, body: formData }));
}

export function batchUrl(batchId, suffix = "") {
  return `/api/batches/${encodeURIComponent(batchId)}${suffix}`;
}

export function imageUrl(batchId, sourceId, repId) {
  return batchUrl(
    batchId,
    `/sources/${encodeURIComponent(sourceId)}/representations/${encodeURIComponent(repId)}`,
  );
}
