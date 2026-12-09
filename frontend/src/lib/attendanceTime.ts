import { format } from "date-fns";

const TIME_ONLY_PATTERN = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/;

function parseAttendanceTime(value: string, referenceTime: number): number | null {
  const timeOnly = TIME_ONLY_PATTERN.exec(value);
  if (timeOnly) {
    const localDate = new Date(referenceTime);
    localDate.setHours(
      Number(timeOnly[1]),
      Number(timeOnly[2]),
      Number(timeOnly[3] || 0),
      0,
    );
    return localDate.getTime();
  }

  const timestamp = new Date(value).getTime();
  return Number.isNaN(timestamp) ? null : timestamp;
}

export function formatLocalAttendanceTime(value?: string | null): string {
  if (!value) return "";
  const timestamp = new Date(value);
  return Number.isNaN(timestamp.getTime()) ? value : format(timestamp, "hh:mm a");
}

export function getAttendanceElapsedMilliseconds(
  checkInTime: string,
  checkOutTime?: string | null,
  now = Date.now(),
): number {
  const start = parseAttendanceTime(checkInTime, now);
  if (start === null) return 0;

  let end = checkOutTime ? parseAttendanceTime(checkOutTime, now) : now;
  if (end === null) return 0;
  if (checkOutTime && end < start && TIME_ONLY_PATTERN.test(checkOutTime)) {
    end += 24 * 60 * 60 * 1000;
  }
  return Math.max(0, end - start);
}
