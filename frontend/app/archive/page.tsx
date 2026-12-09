"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import useSWR from "swr";
import { listBroadcasts } from "@/lib/api";
import { PanelError } from "@/components/ui/PanelError";
import "./archive.css";

export default function ArchivePage() {
  const { data, error, mutate } = useSWR("archive-broadcasts", () => listBroadcasts(200), { refreshInterval: 60000 });
  const [project, setProject] = useState("");
  const [search, setSearch] = useState("");
  const projects = useMemo(() => Array.from(new Set(data?.map(b => b.project_slug))).sort(), [data]);
  const rows = (data ?? []).filter(b => (!project || b.project_slug === project) &&
    [b.title, b.body, b.source, b.status].some(text => text?.toLowerCase().includes(search.toLowerCase())));
  return <section className="archive-desk">
    <header><h1>Publishing archive</h1><p>Review the last 200 broadcasts and their delivery status.</p></header>
    <p><Link className="desk-text-link" href="/campaigns/dirhaven-alpha">Published on Reddit · DirHaven September alpha launch ↗</Link></p>
    <div className="archive-filters">
      <label>Search broadcasts<input type="search" value={search} onChange={e => setSearch(e.target.value)} /></label>
      <label>Project<select value={project} onChange={e => setProject(e.target.value)}><option value="">All projects</option>
        {projects.map(p => <option key={p}>{p}</option>)}</select></label>
    </div>
    {error && <PanelError error={error} onRetry={() => mutate()} />}
    {!data && !error && <p role="status">Loading archive…</p>}
    {data && !rows.length && <p>No broadcasts match these filters.</p>}
    {data && rows.map(b => <article key={b.id}><div className="archive-stamp">
      <time dateTime={b.created_at}>{new Date(b.created_at).toLocaleDateString(undefined,{year:"numeric",month:"short",day:"numeric"})}</time>
      <span>{b.project_slug}</span></div>
      <div><h2>{b.title || b.body?.split("\n")[0] || b.kind}</h2>
      {b.body && <details><summary>Read full copy</summary><p>{b.body}</p></details>}
      <small>{b.platforms.join(" · ")} · {b.source}</small></div>
      <strong>{b.status.replaceAll("_", " ")}</strong>
    </article>)}
  </section>;
}
