/** Monday–Friday days from start to end, both included ("YYYY-MM-DD" strings). Mirrors the backend's working_days(). */
export function workingDays(start, end) {
  if (!start || !end) return 0;
  const [y1, m1, d1] = start.split("-").map(Number);
  const [y2, m2, d2] = end.split("-").map(Number);
  const a = Date.UTC(y1, m1 - 1, d1);
  const b = Date.UTC(y2, m2 - 1, d2);
  if (Number.isNaN(a) || Number.isNaN(b) || b < a) return 0;
  let days = 0;
  for (let t = a; t <= b; t += 86_400_000) {
    const weekday = new Date(t).getUTCDay();
    if (weekday !== 0 && weekday !== 6) days += 1;
  }
  return days;
}
