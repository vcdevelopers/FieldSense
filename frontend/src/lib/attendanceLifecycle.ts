export type AttendanceLifecycleOperation = "check_in" | "check_out";

export interface PendingAttendanceRequest {
  idempotencyKey: string;
  payload: Record<string, unknown>;
}

function storageKey(userId: string, operation: AttendanceLifecycleOperation): string {
  return `fieldsense:attendance-lifecycle:${userId}:${operation}`;
}

export function readPendingAttendanceRequest(
  storage: Pick<Storage, "getItem">,
  userId: string,
  operation: AttendanceLifecycleOperation,
): PendingAttendanceRequest | null {
  const raw = storage.getItem(storageKey(userId, operation));
  if (raw === null) return null;

  const value: unknown = JSON.parse(raw);
  if (
    !value ||
    typeof value !== "object" ||
    typeof (value as PendingAttendanceRequest).idempotencyKey !== "string" ||
    !(value as PendingAttendanceRequest).payload ||
    typeof (value as PendingAttendanceRequest).payload !== "object"
  ) {
    throw new Error("Stored attendance retry data is invalid. Clear the pending request before continuing.");
  }
  return value as PendingAttendanceRequest;
}

export function savePendingAttendanceRequest(
  storage: Pick<Storage, "setItem">,
  userId: string,
  operation: AttendanceLifecycleOperation,
  request: PendingAttendanceRequest,
): void {
  storage.setItem(storageKey(userId, operation), JSON.stringify(request));
}

export function clearPendingAttendanceRequest(
  storage: Pick<Storage, "removeItem">,
  userId: string,
  operation: AttendanceLifecycleOperation,
): void {
  storage.removeItem(storageKey(userId, operation));
}
