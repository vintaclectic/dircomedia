import { loadMission, type Mission } from "@/lib/dirhaven-mission";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { RecentCouncilBroadcasts } from "./recent";
import "../../approvals/review.css";

export const dynamic = "force-dynamic";

export default async function CouncilPage() {
  let data: Mission | null = null;
  let issue = "";
  try { data = await loadMission(); }
  catch (error) { issue = error instanceof Error ? error.message : "The mission record is unavailable."; }
  return <div className="desk-page rd-page">
    <header className="desk-pagehead"><div><h1 className="desk-title">DirHaven mission record</h1>
      <p className="desk-subtitle">{data?.mission || "Campaign findings, decisions, and the drafts sent to the approval desk."}</p></div>
      <Link href="/approvals" className="rd-link">Approval desk <ArrowRight size={15}/></Link></header>
    {issue && <p role="alert" className="desk-error">{issue}</p>}
    {!issue && !data && <p className="desk-empty">A mission record has yet to be filed.</p>}
    {data && <>
      <div className="rd-council-status">
        {data.brand && <strong>{data.brand}</strong>}{data.phase && <span className="rd-state">{data.phase}</span>}
        {data.reviewed_at && <span className="rd-small">Reviewed <time>{data.reviewed_at}</time></span>}
      </div>
      <div className="rd-council-grid"><div className="rd-council-main">
        {data.original_publication && <section><h2 className="desk-section-title">Published Reddit campaign</h2>
          <p>September alpha launch · u/{data.original_publication.author} · r/{data.original_publication.community}</p>
          <Link href="/campaigns/dirhaven-alpha" className="rd-link">Open original campaign and Reddit reply <ArrowRight size={15}/></Link>
        </section>}
        <section><h2 className="desk-section-title">Independent findings</h2>
          {data.reviews.length ? data.reviews.map((r,i) => <article className="rd-review" key={i}><h3>{r.reviewer}</h3><p>{r.finding}</p></article>) : <p className="desk-empty">No findings recorded yet.</p>}
        </section>
        <section><h2 className="desk-section-title">Competing drafts</h2>
          {data.candidates.length ? data.candidates.map((c,i) => <article className="rd-candidate" key={i}>
            <h3>{c.name}</h3><p>{c.copy}</p>{c.decision && <p className="rd-small">{c.decision}</p>}</article>) : <p className="desk-empty">No drafts recorded yet.</p>}
        </section>
      </div><div className="rd-council-side">
        <section><h2 className="desk-section-title">Decisions</h2>
          {data.decisions.length ? data.decisions.map((decision,i) => <p className="rd-decision" key={i}>{decision}</p>) : <p className="desk-empty">No decisions recorded yet.</p>}
          {data.selected_broadcast_id && <Link className="rd-link" href={"/approvals#draft-" + encodeURIComponent(data.selected_broadcast_id)}>Open selected broadcast <ArrowRight size={14}/></Link>}
        </section>
        <section><h2 className="desk-section-title">Community response</h2><p className="rd-council-summary">{data.feedback_summary || "No community response has been recorded."}</p></section>
        {data.evidence.length > 0 && <section><h2 className="desk-section-title">Evidence</h2><ul className="rd-source-list">
          {data.evidence.map((source,i) => <li key={i}>{/^https?:\/\//i.test(source.url) ? <a className="rd-link" href={source.url} rel="noreferrer" target="_blank">{source.label} ↗</a> : source.label}</li>)}
        </ul></section>}
      </div></div>
    </>}
    <RecentCouncilBroadcasts/>
  </div>;
}
