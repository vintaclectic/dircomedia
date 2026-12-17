"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import useSWRInfinite from "swr/infinite";
import { getLibrary } from "@/lib/api";
import { PostRow, STATE } from "@/components/hub";
import { PanelError } from "@/components/ui/PanelError";
import type { PostState } from "@/lib/types";
import { ago, channel } from "@/lib/when";

const PAGE = 30;
const SORTS = [["newest", "Newest first"], ["oldest", "Oldest first"], ["posted", "Latest to go live"], ["views", "Most views"], ["clicks", "Most clicks"], ["likes", "Most likes"]] as const;
const ORDER: PostState[] = ["live", "scheduled", "waiting", "held", "draft", "ready", "queued", "failed", "vetoed"];

function Library() {
  const params = useSearchParams();
  const [f, setF] = useState(() => ({ project: params.get("project") ?? "", status: params.get("status") ?? "", channel: params.get("channel") ?? "", sort: params.get("sort") ?? "newest", q: params.get("q") ?? "" }));
  const [typed, setTyped] = useState(f.q);
  const set = (change: Partial<typeof f>) => setF(old => ({ ...old, ...change }));
  useEffect(() => { const t = setTimeout(() => set({ q: typed.trim() }), 250); return () => clearTimeout(t); }, [typed]);
  useEffect(() => {
    const q = new URLSearchParams(Object.entries(f).filter(([k, v]) => v && !(k === "sort" && v === "newest")));
    window.history.replaceState(null, "", q.size ? `?${q}` : window.location.pathname);
  }, [f]);
  const { data, error, mutate, setSize, isValidating } = useSWRInfinite(i => ["library", f, i] as const, ([, filters, i]) => getLibrary({ ...filters, offset: i * PAGE, limit: PAGE }),
    { keepPreviousData: true, revalidateFirstPage: false });
  const first = data?.[0], items = data?.flatMap(p => p.items) ?? [], any = f.project || f.status || f.channel || f.q;
  const all = first ? Object.values(first.counts.status).reduce((a, b) => a + b, 0) : 0;

  return <div className="desk-page hb-page">
    <header className="desk-pagehead"><div><h1 className="desk-title">Library</h1>
      <p className="desk-subtitle">Every post and draft, for every project, with how it did.</p></div>
      <Link className="desk-button" href="/#compose">Write something</Link></header>
    {error && <PanelError error={error} onRetry={() => mutate()} />}
    {!first && !error && <p className="desk-empty" role="status">Loading the library…</p>}
    {first && <>
      <dl className="hb-ledger">
        <div><dt>{any ? "Matching" : "Everything"}</dt><dd>{first.total.toLocaleString()}</dd></div>
        <div><dt>Live</dt><dd>{first.stats.live.toLocaleString()}</dd></div>
        <div><dt>Views</dt><dd>{first.stats.measured ? first.stats.views.toLocaleString() : "—"}</dd><small>{first.stats.measured} X posts measured</small></div>
        <div><dt>Clicks</dt><dd>{first.stats.measured ? first.stats.clicks.toLocaleString() : "—"}</dd></div>
        <div><dt>Likes</dt><dd>{first.stats.measured ? first.stats.likes.toLocaleString() : "—"}</dd>{first.measured_at && <small>Updated {ago(first.measured_at)}</small>}</div>
      </dl>
      <div className="hb-controls" style={{ margin: "24px 0 16px", alignItems: "flex-end" }}>
        <label className="hb-field" style={{ flex: "2 1 220px" }}>Search<input type="search" maxLength={200} value={typed} onChange={e => setTyped(e.target.value)} /></label>
        <label className="hb-field" style={{ flex: "1 1 150px" }}>Project<select value={f.project} onChange={e => set({ project: e.target.value })}><option value="">All projects</option>
          {Object.entries(first.names).sort((a, b) => a[1].localeCompare(b[1])).map(([k, name]) => <option key={k} value={k}>{name} ({first.counts.project[k] ?? 0})</option>)}</select></label>
        <label className="hb-field" style={{ flex: "1 1 130px" }}>Channel<select value={f.channel} onChange={e => set({ channel: e.target.value })}><option value="">All channels</option>
          {Object.entries(first.counts.channel).map(([k, n]) => <option key={k} value={k}>{channel(k)} ({n})</option>)}</select></label>
        <label className="hb-field" style={{ flex: "1 1 150px" }}>Order<select value={f.sort} onChange={e => set({ sort: e.target.value })}>{SORTS.map(([k, name]) => <option key={k} value={k}>{name}</option>)}</select></label>
      </div>
      <div className="hb-times" style={{ marginBottom: 20 }} role="group" aria-label="Filter by status">
        <button type="button" className="hb-pill" aria-pressed={!f.status} onClick={() => set({ status: "" })}>All<small>{all}</small></button>
        {ORDER.filter(s => first.counts.status[s] || f.status === s).map(s => <button type="button" key={s} className="hb-pill" aria-pressed={f.status === s} onClick={() => set({ status: s })}>{STATE[s]}<small>{first.counts.status[s] ?? 0}</small></button>)}
      </div>
      <section aria-label="Posts" aria-busy={isValidating}>{items.map(p => <PostRow key={p.kind + p.id + p.status} post={p} onChange={() => void mutate()} />)}</section>
      {!items.length && <p className="desk-empty">Nothing matches. <button type="button" className="desk-button" onClick={() => { setTyped(""); setF({ project: "", status: "", channel: "", sort: "newest", q: "" }); }}>Clear filters</button></p>}
      {items.length < first.total && <p className="hb-actions" style={{ justifyContent: "center" }}><button type="button" className="desk-button" disabled={isValidating} onClick={() => void setSize(n => n + 1)}>{isValidating ? "Loading…" : `Show more (${(first.total - items.length).toLocaleString()} left)`}</button></p>}
    </>}
  </div>;
}

export default function Page() {
  return <Suspense><Library /></Suspense>;
}
