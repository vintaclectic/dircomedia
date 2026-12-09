import Link from "next/link";
import { notFound } from "next/navigation";
import { loadMission } from "@/lib/dirhaven-mission";
import { ReplyDraft } from "./reply";
import "../../approvals/review.css";

export const dynamic = "force-dynamic";
export const metadata = { title: "DirHaven Reddit launch" };

export default async function RedditLaunchPage() {
  const mission = await loadMission();
  const post = mission?.original_publication;
  if (!mission || !post) notFound();
  const correction = mission.candidates.find(draft => draft.action === "reply_to_original");
  const comments = mission.evidence.filter(item => item.url.includes("/comment/"));
  const published = new Intl.DateTimeFormat("en-US", { dateStyle: "long", timeStyle: "short", timeZone: "America/New_York" }).format(new Date(post.published_at));
  return <div className="desk-page rd-page">
    <header className="desk-pagehead"><div><h1 className="desk-title">DirHaven Reddit launch</h1>
      <p className="desk-subtitle">Published in r/{post.community} by u/{post.author}</p></div>
      <Link className="rd-link" href="/council">Council review →</Link></header>
    <div className="rd-council-grid"><div className="rd-council-main">
      <section><h2 className="desk-section-title">Original publication</h2>
        <p><a className="rd-link" href={post.permalink} target="_blank" rel="noreferrer">{post.title}</a></p>
        <p className="rd-small"><time dateTime={post.published_at}>{published} Eastern</time> · {post.publisher} · {post.post_id}</p>
        <Link className="rd-link" href={"/approvals#draft-" + post.receipt_id}>View archived publication receipt →</Link>
        <p>The original headline contains a privacy claim that the implementation review found inaccurate.</p>
      </section>
      {correction && <ReplyDraft copy={correction.copy} permalink={post.permalink}/>}
    </div><div className="rd-council-side">
      <section><h2 className="desk-section-title">Post insights</h2>
        {post.observations.map(note => <p key={note}>{note}</p>)}
        <a className="rd-link" href={post.insights} target="_blank" rel="noreferrer">Open owner insights on Reddit ↗</a></section>
      <section><h2 className="desk-section-title">Reader feedback</h2><p>{mission.feedback_summary}</p>
        <ul className="rd-source-list">{comments.map(item => <li key={item.url}><a className="rd-link" href={item.url} target="_blank" rel="noreferrer">{item.label} ↗</a></li>)}</ul>
        <Link className="rd-link" href="/analytics">See campaign analytics →</Link></section>
      {mission.selected_broadcast_id && <section><h2 className="desk-section-title">Related draft</h2>
        <Link className="rd-link" href={"/approvals#draft-" + mission.selected_broadcast_id}>Review the X correction →</Link></section>}
    </div></div>
  </div>;
}
