export const KIND_LABELS = { phone: "Phone screen", video: "Video call", onsite: "On-site", technical: "Technical", final: "Final round" };
export const RECOMMENDATION_LABELS = { strong_yes: "Strong yes", yes: "Yes", no: "No", strong_no: "Strong no" };
export const RECOMMENDATION_TONE = { strong_yes: "success", yes: "success", no: "danger", strong_no: "danger" };

const pad = (n) => String(n).padStart(2, "0");

/** ISO instant from the API -> "YYYY-MM-DDTHH:mm" in the viewer's time zone, for <input type="datetime-local">. */
export function toLocalInput(iso) {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** "YYYY-MM-DDTHH:mm" typed in the viewer's time zone -> an ISO instant with a zone (what the API requires). */
export function fromLocalInput(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toISOString();
}

/** "Tue, Mar 2, 2027, 14:00 – 15:00" in the viewer's time zone. */
export function formatSlot(startsIso, endsIso) {
  const s = new Date(startsIso), e = new Date(endsIso);
  const day = s.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
  const time = (d) => d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  return `${day}, ${time(s)} – ${time(e)}`;
}

export const isUrl = (text) => /^https?:\/\/\S+$/i.test(text || "");
