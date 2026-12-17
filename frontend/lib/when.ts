/** Times arrive in UTC and are shown in the reader's own zone. */
export const at = (value: string) => new Date(/(Z|[+-]\d\d:\d\d)$/i.test(value) ? value : value + "Z");
const fmt = (o: Intl.DateTimeFormatOptions) => (value: string | Date) => (typeof value === "string" ? at(value) : value).toLocaleString("en-US", o);

export const clock = fmt({ hour: "numeric", minute: "2-digit" });
export const dayTime = fmt({ weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
export const shortDay = fmt({ month: "short", day: "numeric", year: "numeric" });

/** A calendar date such as 2026-12-16, which has no zone to convert. */
export const dateName = (day: string, o: Intl.DateTimeFormatOptions = { weekday: "long", month: "long", day: "numeric" }) =>
  new Date(day + "T12:00:00").toLocaleDateString("en-US", o);

export function ago(value: string | null) {
  if (!value) return "never";
  const m = Math.round((Date.now() - at(value).getTime()) / 60000);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} hours ago` : `${Math.round(m / 1440)} days ago`;
}

/** The value a datetime-local field wants, in the reader's zone. */
export function fieldValue(d: Date) {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

export const CHANNEL: Record<string, string> = {
  twitter: "X", reddit: "Reddit", instagram: "Instagram", tiktok: "TikTok", youtube: "YouTube", discord: "Discord", telegram: "Telegram", bluesky: "Bluesky", pinterest: "Pinterest",
};
export const channel = (name: string) => CHANNEL[name] ?? name;
export const said = (e: unknown) => (e instanceof Error ? e.message : "That did not work. Try again.");
