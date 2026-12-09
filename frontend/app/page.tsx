"use client";

import Link from "next/link";
import { ArrowRight, ArrowUpRight, FilePenLine } from "lucide-react";
import useSWR from "swr";
import { approveContent, getProjects, listContent, listPendingBroadcasts, postNow } from "@/lib/api";
import { ContentCard } from "@/components/ContentCard";
import { QuickPost } from "@/components/QuickPost";
import { PanelError } from "@/components/ui/PanelError";

export default function Dashboard() {
  const content = useSWR("content", () => listContent({ limit: 12 }));
  const projects = useSWR("projects", getProjects);
  const queue = useSWR("desk-pending", listPendingBroadcasts, { refreshInterval: 30000 });
  const next = queue.data?.[0];
  const counts = [
    ["Projects", projects.data?.length],
    ["Latest items", content.data?.length],
    ["Posted in latest", content.data?.filter(item => item.status === "posted").length],
    ["Scheduled in latest", content.data?.filter(item => item.status === "scheduled").length],
  ] as const;
  return (
    <div className="desk-page dashboard">
      <div className="desk-lead">
        <section className="lead-title">
          <p className="desk-kicker"><span className="proof-point" /> Publishing workspace</p>
          <h1 className="desk-title">Campaign <em>desk</em></h1>
          <div className="lead-links">
            <a href="#compose" className="desk-button primary"><FilePenLine size={16} /> Compose a draft</a>
            <Link href="/campaigns/dirhaven-alpha" className="desk-text-link">DirHaven Reddit launch <ArrowUpRight size={15} /></Link>
            <Link href="/council" className="desk-text-link">Council review <ArrowUpRight size={15} /></Link>
          </div>
        </section>
        <section className="proof-feature" aria-label="Approval queue">
          <div className="proof-illustration" aria-hidden="true">
            <div className="press-proof back-proof" /><div className="press-proof red-proof" />
            <div className="press-proof front-proof"><i className="proof-band" /><i className="proof-hatch" /><i className="proof-lines" /></div>
          </div>
          <div className="proof-copy">
            <p className="desk-kicker">Approval queue</p>
            <h2>{queue.data ? (queue.data.length ? `${queue.data.length} awaiting review` : "Queue clear") : queue.error ? "Queue unavailable" : "Loading queue…"}</h2>
            {next && <p className="proof-excerpt">{next.title || next.body}</p>}
            {queue.error && !queue.data && <button className="proof-retry" onClick={() => queue.mutate()}>Retry queue</button>}
            <Link href="/approvals">Open approvals <ArrowRight size={16} /></Link>
          </div>
        </section>
      </div>
      <dl className="desk-ledger">{counts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value ?? "—"}</dd></div>)}</dl>
      <div className="desk-columns">
        <section className="feed">
          <div className="section-heading"><h2 className="desk-section-title">Recent content</h2><Link className="desk-text-link" href="/content">View library <ArrowRight size={14} /></Link></div>
          {content.error && !content.data ? <PanelError error={content.error} onRetry={() => content.mutate()} />
            : !content.data ? <p className="desk-empty" role="status">Loading content…</p>
            : content.data.length === 0 ? <div className="desk-empty">Your content library is empty. Compose a draft to get started.</div>
            : content.data.map(item => <ContentCard key={item.id} content={item}
              onPostNow={async id => { await postNow(id); await content.mutate(); }}
              onApprove={async id => { await approveContent(id); await content.mutate(); }} />)}
          <div className="project-register">
            <h2 className="desk-section-title">Projects</h2>
            {projects.error && !projects.data ? <PanelError error={projects.error} onRetry={() => projects.mutate()} compact />
              : !projects.data ? <p className="desk-meta">Loading projects…</p> : projects.data.length
              ? <ul>{projects.data.map(p => <li key={p.id}>{p.name}</li>)}</ul> : <p className="desk-meta">No projects available.</p>}
          </div>
        </section>
        <section id="compose" className="composer"><QuickPost /></section>
      </div>
    </div>
  );
}
