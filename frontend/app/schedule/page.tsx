"use client";

import Link from "next/link";
import useSWR from "swr";
import { listSchedules } from "@/lib/api";
import { PanelError } from "@/components/ui/PanelError";
import type { Schedule } from "@/lib/types";
import desk from "../editorial-views.module.css";

const categories = ["Upcoming", "Overdue", "Posted"] as const;
type Category = (typeof categories)[number];

function dateOf(value: string) {
  // The backend serves UTC SQLite timestamps with or without an explicit offset.
  return new Date(/(Z|[+-]\d\d:\d\d)$/i.test(value) ? value : value + "Z");
}

function ScheduleRow({ entry, status }: { entry: Schedule; status: Category }) {
  const date = dateOf(entry.scheduled_at);
  const valid = Number.isFinite(date.getTime());
  return (
    <li>
      <time className={desk.day} dateTime={valid ? date.toISOString() : undefined}>
        <strong>{valid ? date.getUTCDate() : "—"}</strong>
        <small>{valid ? date.toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" }) : "Unknown date"}</small>
      </time>
      <div>
        <div className={desk.time}>{valid ? date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: "UTC" }) : "Time unavailable"}
          {entry.platforms.length > 0 && <> · {entry.platforms.map(p => p === "twitter" ? "X" : p).join(", ")}</>}</div>
        <div className={desk.id}>Content {entry.content_id}</div>
      </div>
      <span className={desk.status} data-state={status}>{status}</span>
    </li>
  );
}

export default function SchedulePage() {
  const { data, error, mutate } = useSWR("schedules-all", () => listSchedules(false), { refreshInterval: 60_000 });
  const groups: Record<Category, Schedule[]> = { Upcoming: [], Overdue: [], Posted: [] };
  const now = Date.now();
  for (const item of data ?? []) {
    const status = item.is_posted ? "Posted" : dateOf(item.scheduled_at).getTime() < now ? "Overdue" : "Upcoming";
    groups[status].push(item);
  }
  groups.Posted.reverse();
  return (
    <div className="desk-page">
      <header className={`desk-pagehead ${desk.pageHead}`}>
        <div><h1 className="desk-title">Publishing schedule</h1>
          <p className="desk-subtitle">Scheduled content and its posting status.</p></div>
        <Link href="/content" className="desk-button">Content library</Link>
      </header>
      <div className={desk.toolbar}>
        <dl className={desk.counts}>{categories.map(c => <div key={c}><dt>{c}</dt><dd>{data ? groups[c].length : "—"}</dd></div>)}</dl>
        <span className={desk.meta}>Times in UTC</span>
      </div>
      {error && <PanelError error={error} onRetry={mutate} />}
      {!data && !error && <p className={desk.state} role="status">Loading schedule…</p>}
      {data?.length === 0 && <section className="desk-empty"><h2>No scheduled content</h2>
        <p>The content scheduler has no entries. External campaign timers do not appear in this queue.</p></section>}
      {data && categories.map(status => groups[status].length > 0 && (
        <section className={desk.section} key={status}>
          <div className={desk.sectionHead}><h2 className="desk-section-title">{status}</h2></div>
          <ul className={desk.agenda}>{groups[status].map(entry => <ScheduleRow key={entry.id} entry={entry} status={status} />)}</ul>
        </section>
      ))}
    </div>
  );
}
