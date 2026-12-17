"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { getCalendar, getLibrary } from "@/lib/api";
import AutopilotStrip from "../approvals/autopilot";
import "../approvals/review.css";
import { HourScale, HourTape, PostRow } from "@/components/hub";
import { PanelError } from "@/components/ui/PanelError";
import { ago, at, dayTime } from "@/lib/when";

const MIN = 60000;

export default function CalendarPage() {
  const { data, error, mutate } = useSWR("calendar", getCalendar, { refreshInterval: 30000 });
  const [picked, setPicked] = useState("");
  const [search, setSearch] = useState("");
  const drafts = useSWR(["picker", search], () => getLibrary({ status: "waiting", q: search, limit: 8 }), { keepPreviousData: true });
  const refresh = () => { setPicked(""); void mutate(); void drafts.mutate(); };
  const today = new Date();
  const days = Array.from({ length: 7 }, (_, i) => new Date(today.getFullYear(), today.getMonth(), today.getDate() + i));
  const marks = data ? [
    ...data.scheduled.map(p => ({ at: p.due_at!, label: p.project_name, kind: "planned" as const })),
    ...data.posted.map(p => ({ at: p.posted_at!, label: `${p.project_name}, sent`, kind: "sent" as const })),
    ...(data.auto.next ? [{ at: data.auto.next.at, label: "Auto-poster", kind: "auto" as const }] : []),
  ] : [];
  // An hour picked on the board means ten past it; the current hour means a few minutes from now.
  const start = picked ? new Date(Math.max(new Date(picked).getTime() + 10 * MIN, Date.now() + 5 * MIN)).toISOString() : undefined;

  return <div className="desk-page hb-page">
    <header className="desk-pagehead"><div><h1 className="desk-title">Calendar</h1>
      <p className="desk-subtitle">Pick an hour, pick a draft. It goes out on its own.</p></div>
      {data && <span className="hb-live" data-on={data.running}>{data.running ? `Publisher running, checked ${ago(data.checked_at)}` : `Publisher stopped. Last checked ${ago(data.checked_at)}`}</span>}</header>
    {error && <PanelError error={error} onRetry={mutate} />}
    {!data && !error && <p className="desk-empty" role="status">Loading the calendar…</p>}
    {data && <>
      <section aria-label="The next seven days">
        <div className="hb-week">{days.map(d => <div key={d.toISOString()}>
          <time dateTime={d.toISOString().slice(0, 10)}><strong>{d.toDateString() === today.toDateString() ? "Today" : d.toLocaleDateString("en-US", { weekday: "long" })}</strong><span>{d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}</span></time>
          <HourTape day={d} hours={data.hours} marks={marks.filter(m => at(m.at).toDateString() === d.toDateString())} picked={picked} onPick={t => setPicked(t.toISOString())} />
        </div>)}<div><span /><HourScale /></div></div>
        <ul className="hb-key"><li><b />Warmer hours did better for you</li><li><span className="hb-marks"><i data-kind="planned" /></span>Scheduled</li><li><span className="hb-marks"><i data-kind="auto" /></span>Auto-poster</li><li><span className="hb-marks"><i data-kind="sent" /></span>Sent</li></ul>
      </section>

      {data.missed.length > 0 && <section className="hb-section"><header><h2 className="desk-section-title">Missed</h2><p>Held back so nothing goes out late without you</p></header>
        {data.missed.map(p => <PostRow key={p.id} post={p} onChange={refresh} start={start} />)}</section>}

      <section className="hb-section"><header><h2 className="desk-section-title">Going out</h2><p>{data.scheduled.length ? `${data.scheduled.length} scheduled` : ""}</p></header>
        <AutopilotStrip />
        {data.scheduled.map(p => <PostRow key={p.id + p.due_at} post={p} onChange={refresh} start={start} />)}
        {!data.scheduled.length && <p className="desk-empty">Nothing is scheduled. Choose a draft below, or take one from the <Link className="desk-text-link" href="/council">daily review</Link>.</p>}
      </section>

      <section className="hb-section" id="drafts"><header><h2 className="desk-section-title">{start ? `Choose a post for ${dayTime(start)}` : "Drafts you can schedule"}</h2>
        <p>{drafts.data ? `${drafts.data.total} waiting` : ""}</p></header>
        <label className="hb-field" style={{ maxWidth: 420, marginBottom: 16 }}>Search drafts<input type="search" value={search} onChange={e => setSearch(e.target.value)} /></label>
        {drafts.error && <PanelError error={drafts.error} onRetry={drafts.mutate} />}
        {drafts.data?.items.map(p => <PostRow key={p.id + (start ?? "")} post={p} onChange={refresh} start={start} />)}
        {drafts.data && !drafts.data.items.length && <p className="desk-empty">{search ? "No waiting draft matches that." : "No drafts are waiting."}</p>}
        {drafts.data && drafts.data.total > 8 && <p className="hb-actions"><Link className="desk-text-link" href="/content?status=waiting">See all {drafts.data.total}</Link></p>}
      </section>

      <section className="hb-section"><header><h2 className="desk-section-title">Sent in the last two weeks</h2><p>{data.posted.length || ""}</p></header>
        {[...data.posted].reverse().slice(0, 12).map(p => <PostRow key={p.id} post={p} onChange={refresh} />)}
        {!data.posted.length && <p className="desk-empty">Nothing went out in the last two weeks.</p>}
        {data.posted.length > 12 && <p className="hb-actions"><Link className="desk-text-link" href="/content?status=live&sort=posted">See everything that is live</Link></p>}
      </section>
    </>}
  </div>;
}
