"use client";

import Link from "next/link";
import { ArrowRight, ArrowUpRight, FilePenLine } from "lucide-react";
import useSWR from "swr";
import { getCalendar, getDaily, getLibrary, listPendingBroadcasts } from "@/lib/api";
import { HourScale, HourTape, PostRow } from "@/components/hub";
import { QuickPost } from "@/components/QuickPost";
import { PanelError } from "@/components/ui/PanelError";
import { dateName, dayTime } from "@/lib/when";

export default function Dashboard() {
  const library = useSWR("desk-library", () => getLibrary({ status: "live", sort: "posted", limit: 5 }));
  const queue = useSWR("desk-pending", listPendingBroadcasts, { refreshInterval: 30000 });
  const calendar = useSWR("calendar", getCalendar, { refreshInterval: 60000 });
  const daily = useSWR(["daily", ""], () => getDaily());
  const next = queue.data?.[0], brief = daily.data?.brief, c = calendar.data;
  const ahead = c ? [...c.scheduled.map(p => ({ key: p.id, at: p.due_at!, who: p.project_name, text: p.title || p.body || "" })),
    ...(c.auto.next ? [{ key: "auto", at: c.auto.next.at, who: "Auto-poster", text: c.auto.next.text }] : [])].sort((a, b) => a.at.localeCompare(b.at)).slice(0, 4) : [];
  const today = new Date();
  return (
    <div className="desk-page dashboard">
      <div className="desk-lead">
        <section className="lead-title">
          <p className="desk-kicker" style={{ textTransform: "none", letterSpacing: 0, fontSize: 14 }}>{brief ? dateName(brief.day) : "Publishing workspace"}</p>
          <h1 className="desk-title" style={{ fontSize: "clamp(42px,5.2vw,78px)" }}>{brief?.headline ?? <>Campaign <em>desk</em></>}</h1>
          {brief && <p className="desk-subtitle">{brief.recap}</p>}
          <div className="lead-links">
            <Link href="/council" className="desk-button primary">Read the daily review <ArrowRight size={16} /></Link>
            <a href="#compose" className="desk-text-link"><FilePenLine size={15} /> Write something</a>
          </div>
        </section>
        <section className="proof-feature" aria-label="Approval queue">
          <div className="proof-illustration" aria-hidden="true">
            <div className="press-proof back-proof" /><div className="press-proof red-proof" />
            <div className="press-proof front-proof"><span className="proof-band" /><span className="proof-hatch" /><span className="proof-lines" /></div>
          </div>
          <div className="proof-copy">
            <h2>{queue.data ? (queue.data.length ? `${queue.data.length} awaiting review` : "Queue clear") : queue.error ? "Queue unavailable" : "Loading queue…"}</h2>
            {next && <p className="proof-excerpt">{next.title || next.body}</p>}
            {queue.error && !queue.data && <button className="proof-retry" onClick={() => queue.mutate()}>Retry queue</button>}
            <Link href="/approvals">Open approvals <ArrowRight size={16} /></Link>
          </div>
        </section>
      </div>
      <section aria-labelledby="ahead" style={{ marginBottom: 44 }}>
        <div className="section-heading"><h2 id="ahead" className="desk-section-title">Going out</h2><Link className="desk-text-link" href="/schedule">Open calendar <ArrowRight size={14} /></Link></div>
        {calendar.error && !c ? <PanelError error={calendar.error} onRetry={() => calendar.mutate()} /> : c && <>
          <HourTape day={today} hours={c.hours} marks={[...c.scheduled.map(p => ({ at: p.due_at!, label: p.project_name, kind: "planned" as const })),
            ...c.posted.map(p => ({ at: p.posted_at!, label: `${p.project_name}, sent`, kind: "sent" as const })), ...(c.auto.next ? [{ at: c.auto.next.at, label: "Auto-poster", kind: "auto" as const }] : [])]} /><HourScale />
          {ahead.length ? <ul className="hb-next" style={{ marginTop: 16 }}>{ahead.map(a => <li key={a.key}><time dateTime={a.at}>{dayTime(a.at)}</time><span><strong>{a.who}.</strong> {a.text}</span></li>)}</ul>
            : <p className="hb-note">Nothing is scheduled yet. The warm hours above are the best ones to fill.</p>}</>}
      </section>
      <div className="desk-columns">
        <section className="feed">
          <div className="section-heading"><h2 className="desk-section-title">Latest live</h2><Link className="desk-text-link" href="/content">Open library <ArrowUpRight size={14} /></Link></div>
          {library.error && !library.data ? <PanelError error={library.error} onRetry={() => library.mutate()} />
            : !library.data ? <p className="desk-empty" role="status">Loading…</p>
            : library.data.items.map(p => <PostRow key={p.id} post={p} onChange={() => void library.mutate()} />)}
        </section>
        <section id="compose" className="composer"><QuickPost /></section>
      </div>
    </div>
  );
}
