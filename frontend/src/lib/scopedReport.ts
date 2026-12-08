/** The report endpoint applies employee and tenant scope before returning rows. */
export async function fetchScopedReport(filters: Record<string, string>, signal: AbortSignal) {
  const query = new URLSearchParams(filters);
  const response = await fetch(`/api/ops/reports/?${query}`, { signal });
  if (!response.ok) {
    throw new Error(response.status === 403 ? "Your account cannot view this report." : "Unable to load this report.");
  }
  const payload = await response.json();
  return {
    data: Array.isArray(payload.data) ? payload.data : [],
    summary: Array.isArray(payload.summary) ? payload.summary : [],
  };
}
