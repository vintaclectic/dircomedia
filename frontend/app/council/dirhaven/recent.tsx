"use client";

import useSWR from "swr";
import { listBroadcasts } from "@/lib/api";
import { BroadcastState, Delivery, OpenDraft, draftName, localDate, projectName } from "../../approvals/desk";

const readCouncil = async () => (await listBroadcasts(200)).filter(row => row.source === "dirhaven-council");

export function RecentCouncilBroadcasts() {
  const { data, error, mutate } = useSWR("source-dirhaven-council", readCouncil, { refreshInterval: 30000 });
  return <section className="rd-secondary">
    <div className="rd-heading"><h2 className="desk-section-title">Council submissions</h2><button className="rd-refresh" onClick={() => void mutate()}>Refresh</button></div>
    {error && <p role="alert" className="desk-error">Could not update council submissions. {error instanceof Error && error.message}</p>}
    {!data && !error && <p role="status" className="desk-empty">Loading submissions…</p>}
    {data?.length === 0 && <p className="desk-empty">No DirHaven council submissions in the latest 200 broadcasts.</p>}
    {data?.map(row => <article className="rd-record" key={row.id}>
      <header><strong>{draftName(row)}</strong><BroadcastState status={row.status}/></header>
      {row.title && row.body && <p>{row.body}</p>}
      <p className="rd-small">{projectName(row.project_slug)} · {row.source} · {localDate(row.created_at)}</p>
      {row.status === "pending_approval" ? <OpenDraft row={row}/> : <Delivery row={row}/>}
    </article>)}
  </section>;
}
