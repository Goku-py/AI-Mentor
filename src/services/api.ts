export const API_BASE = import.meta.env.VITE_API_URL || "";

export async function analyzeCode(
  code: string,
  language: string,
  signal?: AbortSignal,
): Promise<Response> {
  return fetch(`${API_BASE}/api/v1/analyze`, {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, language }),
  });
}
