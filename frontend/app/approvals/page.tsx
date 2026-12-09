"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { ArrowLeft, ArrowRight, Check, ClipboardCopy, RefreshCw } from "lucide-react";
import { listPendingBroadcasts, listBroadcasts, approveBroadcast, vetoBroadcast, getConnectionHealth, getBroadcast } from "@/lib/api";
import type { Broadcast } from "@/lib/types";
import { BroadcastState, Delivery, channelName, draftName, localDate, projectName } from "./desk";
import "./review.css";

const PAGE_SIZE = 7;
const getRecent = () => listBroadcasts(50);
const message = (error: unknown) => error instanceof Error ? error.message : "Request failed. Please try again.";

function ManualCopy({ row }: { row: Broadcast }) {
  const [notice, setNotice] = useState("");
  const [fallback, setFallback] = useState("");
  async function copy(label: string, value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setFallback("");
      setNotice(label + " copied. The draft is still awaiting approval.");
    } catch {
      setFallback(value);
      setNotice("Select and copy the text below.");
    }
  }
  return <details className="rd-manual"><summary><ClipboardCopy size={15} /> Manual Reddit copy</summary>
    <p>Copy the draft into Reddit’s submission form. After posting manually, save the permalink and veto the pending copy here to prevent a duplicate.</p>
    <div className="rd-actions">
      {row.title && <button className="desk-button" onClick={() => copy("Title", row.title!)}>Copy title</button>}
      {row.body && <button className="desk-button" onClick={() => copy("Body", row.body!)}>Copy body</button>}
      <a className="rd-link" href="https://www.reddit.com/submit/" target="_blank" rel="noreferrer">Open Reddit ↗</a>
    </div>
    {notice && <p role="status">{notice}</p>}
    {fallback && <textarea className="rd-selection" aria-label="Text to copy manually" value={fallback} readOnly onFocus={event => event.target.select()} />}
  </details>;
}

export default function ApprovalsPage() {
  const queue = useSWR("approval-pending", listPendingBroadcasts, { refreshInterval: 15000 });
  const recent = useSWR("approval-recent", getRecent, { refreshInterval: 15000 });
  const health = useSWR("approval-health", getConnectionHealth, { refreshInterval: 120000, revalidateOnFocus: false });
  const [selected, setSelected] = useState("");
  const [page, setPage] = useState(0);
  const [confirming, setConfirming] = useState("");
  const [busy, setBusy] = useState("");
  const acting = useRef(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const pending = queue.data ?? [];
  const selectedIndex = pending.findIndex(row => row.id === selected);
  const pageIndex = Math.min(page, Math.max(0, Math.ceil(pending.length / PAGE_SIZE) - 1));
  const row = selectedIndex >= 0 ? pending[selectedIndex] : pending[pageIndex * PAGE_SIZE];
  const [target, setTarget] = useState("");
  const [linkedId, setLinkedId] = useState("");
  const linked = useSWR(linkedId && queue.data && !pending.some(item => item.id === linkedId)
    ? ["approval-detail", linkedId] : null, ([, id]) => getBroadcast(id));
  useEffect(() => {
    function readHash() {
      const id = window.location.hash.startsWith("#draft-") ? window.location.hash.slice(7) : "";
      setTarget(id); setLinkedId(id);
    }
    readHash();
    window.addEventListener("hashchange", readHash);
    return () => window.removeEventListener("hashchange", readHash);
  }, []);
  useEffect(() => {
    if (!target || !queue.data) return;
    const index = queue.data.findIndex(item => item.id === target);
    if (index >= 0) {
      setPage(Math.floor(index / PAGE_SIZE));
      setSelected(target);
    }
    setTarget("");
  }, [target, queue.data]);
  const latest = recent.data?.filter(item => item.status !== "pending_approval");
  const history = linked.data && linked.data.status !== "pending_approval" && !latest?.some(item => item.id === linkedId)
    ? [linked.data, ...(latest || [])] : latest;
  useEffect(() => {
    if (!linkedId || !linked.data || linked.data.status === "pending_approval") return;
    const record = document.getElementById("draft-" + linkedId);
    if (record instanceof HTMLDetailsElement) {
      record.open = true;
      record.scrollIntoView({ block: "nearest" });
    }
  }, [linkedId, linked.data]);
  const reddit = health.data?.reddit;
  const redditHeld = row?.platforms.includes("reddit") && reddit?.live === false;
  const redditOnlyHeld = redditHeld && row?.platforms.length === 1;

  function choose(id: string) {
    setSelected(id); setLinkedId(""); setConfirming(""); setError(""); setNotice("");
  }

  async function act(item: Broadcast, action: "approve" | "veto") {
    if (acting.current) return;
    acting.current = true;
    setBusy(item.id); setError(""); setNotice(""); setConfirming("");
    try {
      const result = await (action === "approve" ? approveBroadcast(item.id) : vetoBroadcast(item.id));
      setNotice(action === "approve" ? "Approval recorded. Check recent decisions for delivery." : "Draft vetoed.");
      await queue.mutate(previous => previous?.filter(draft => draft.id !== item.id), { revalidate: false });
      await recent.mutate(previous => [result, ...(previous || []).filter(draft => draft.id !== result.id)], { revalidate: false });
    } catch (e) {
      setError(message(e));
    } finally {
      await Promise.allSettled([queue.mutate(), recent.mutate()]);
      acting.current = false; setBusy("");
    }
  }

  return <div className="desk-page rd-page">
    <header className="desk-pagehead"><div><h1 className="desk-title">Approval desk</h1>
      <p className="desk-subtitle">Read the copy, check its destinations, and decide what goes out.</p></div>
      <Link href="/council" className="rd-link">Council review <ArrowRight size={15}/></Link></header>

    {linked.error && <p role="alert" className="desk-error">The linked broadcast could not be loaded. {message(linked.error)}</p>}
    {error && <p role="alert" className="desk-error">{error}</p>}
    {notice && <p role="status" className="rd-notice"><Check size={15}/>{notice}</p>}
    <section aria-labelledby="queue-title">
      <div className="rd-heading"><h2 id="queue-title" className="desk-section-title">Awaiting approval</h2>
        {queue.data && <span className="rd-number">{pending.length}</span>}
        <button className="rd-refresh" onClick={() => void Promise.allSettled([queue.mutate(), recent.mutate(), health.mutate()])}>
          <RefreshCw size={14}/> Refresh</button></div>
      {queue.error && <p role="alert" className="desk-error">Queue update failed. {message(queue.error)}</p>}
      {!queue.data && !queue.error && <p className="desk-empty" role="status">Loading the approval queue…</p>}
      {queue.data && pending.length === 0 && <p className="desk-empty">The queue is clear.</p>}
      {row && <div className="rd-workspace">
        <nav className="rd-index" aria-label="Pending drafts">
          {pending.slice(pageIndex * PAGE_SIZE, (pageIndex + 1) * PAGE_SIZE).map(item =>
            <button key={item.id} className="rd-item" aria-current={row.id === item.id ? "true" : undefined}
              onClick={() => choose(item.id)} disabled={!!busy}>
              <span className="rd-tag">{projectName(item.project_slug)}</span>
              <span className="rd-item-title">{draftName(item)}</span>
              <span className="rd-small">{item.platforms.map(channelName).join(" · ")}</span>
            </button>)}
          {pending.length > PAGE_SIZE && <div className="rd-pager">
            <button aria-label="Previous queue page" disabled={!pageIndex || !!busy} onClick={() => {setPage(pageIndex - 1); choose("");}}><ArrowLeft size={16}/></button>
            <span>{pageIndex + 1} / {Math.ceil(pending.length / PAGE_SIZE)}</span>
            <button aria-label="Next queue page" disabled={(pageIndex+1)*PAGE_SIZE >= pending.length || !!busy} onClick={() => {setPage(pageIndex + 1); choose("");}}><ArrowRight size={16}/></button>
          </div>}
        </nav>
        <article className="rd-proof" key={row.id} id={"draft-" + row.id}>
          <div className="rd-byline"><span className="rd-tag">{projectName(row.project_slug)}</span><BroadcastState status={row.status}/></div>
          {row.title && <h3 className="rd-proof-title">{row.title}</h3>}
          {row.body && <p className="rd-copy">{row.body}</p>}
          {!row.title && !row.body && <p className="rd-small">No text attached.</p>}
          {row.media_url && /^https?:\/\//i.test(row.media_url) && <a className="rd-link" href={row.media_url} target="_blank" rel="noreferrer">View attached media ↗</a>}
          <dl className="rd-metadata"><div><dt>Destination</dt><dd>{row.platforms.map(channelName).join(" · ") || "Unspecified"}</dd></div>
            <div><dt>Source</dt><dd>{row.source}</dd></div><div><dt>Submitted</dt><dd>{localDate(row.created_at)}</dd></div>
            <div><dt>Format</dt><dd>{row.kind} · {row.content_type}</dd></div></dl>
          {row.platforms.includes("reddit") && <ManualCopy row={row}/>}
          {redditHeld && <p className="rd-warning">{reddit?.error || "The latest connection check reports Reddit unavailable."} <Link href="/settings/connections" className="rd-link">Connections →</Link></p>}
          {confirming === row.id && <p className="rd-warning" role="status">Confirm to send this draft to the publisher for {row.platforms.map(channelName).join(", ")}.</p>}
          <div className="rd-actions">
            <button className="desk-button primary" disabled={!!busy || redditOnlyHeld || !!queue.error} onClick={() =>
              confirming === row.id ? void act(row, "approve") : setConfirming(row.id)}>
              {busy === row.id ? "Saving…" : confirming === row.id ? "Confirm approval" : "Approve draft"}</button>
            {confirming === row.id && <button className="desk-button" onClick={() => setConfirming("")}>Back</button>}
            <button className="rd-veto" disabled={!!busy || !!queue.error} onClick={() => void act(row, "veto")}>Veto</button>
          </div>
        </article>
      </div>}
    </section>

    <section className="rd-secondary"><h2 className="desk-section-title">Recent decisions</h2>
      {recent.error && <p role="alert" className="desk-error">History update failed. {message(recent.error)}</p>}
      {!recent.data && !recent.error && <p role="status" className="desk-empty">Loading recent decisions…</p>}
      {history?.length === 0 && <p className="desk-empty">No decisions in the latest 50 submissions.</p>}
      {history?.map(item => <details className="rd-history" id={"draft-" + item.id} key={item.id}><summary><span>{draftName(item)}</span><BroadcastState status={item.status}/></summary>
        <p className="rd-small">{projectName(item.project_slug)} · {item.source} · {localDate(item.updated_at || item.created_at)}</p>
        {item.error && <p className="rd-failure">{item.error}</p>}<Delivery row={item}/>
      </details>)}
    </section>

    <details className="rd-secondary rd-connections"><summary>Connection health</summary>
      {health.error && <p role="alert" className="desk-error">{message(health.error)}</p>}
      {!health.data && !health.error && <p role="status">Loading connection checks…</p>}
      {health.data && <ul className="rd-receipts">{Object.entries(health.data).map(([name, state]) => <li key={name}><strong>{channelName(name)}</strong>
        <span>{state.live === true ? "Live" : state.live === false ? "Unavailable" : state.configured ? "Configured · unverified" : state.configured === false ? "Unconfigured" : "Unknown"}</span></li>)}</ul>}
      <Link href="/settings/connections" className="rd-link">Manage connections →</Link>
    </details>
  </div>;
}
