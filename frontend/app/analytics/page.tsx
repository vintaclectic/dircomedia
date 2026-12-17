"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { getStats } from "@/lib/api";
import { PostRow } from "@/components/hub";
import { PanelError } from "@/components/ui/PanelError";
import { ago, at } from "@/lib/when";
import desk from "../editorial-views.module.css";

const thread = "https://www.reddit.com/r/opendirectories/comments/1wqa764/";
const commission = [
  { label: "Positive organic comments", weight: 35, observation: "Five favorable reader comments in the reviewed sample." },
  { label: "Upvotes on positive comments", weight: 30, observation: "Exact upvotes unknown. The five comments had a combined public score of 36." },
  { label: "Positive follow-up conversations", weight: 25, observation: "Unknown. A reply from the publisher alone does not establish a positive conversation." },
  { label: "Organic recommendations", weight: 10, observation: "Unknown. The available sample does not establish a recommendation count." },
];

function CommunityEvidence() {
  return (
    <section className="hb-section" aria-labelledby="community-heading">
      <div className={desk.sectionHead}>
        <h2 className="desk-section-title" id="community-heading">Community response</h2>
        <span className={desk.meta}>Historical sample · 26 Nov 2026 ET</span>
      </div>
      <p className={desk.note}>DirHaven’s September alpha thread on r/opendirectories drew interest in home-server playback and testing. Readers also raised bandwidth, caching, and monetization concerns. <Link className={desk.source} href="/campaigns/dirhaven-alpha">Open the original campaign and its Reddit thread</Link>.</p>
      <dl className={desk.measureList}>
        {commission.map(metric => <div key={metric.label} className={desk.measure}>
          <dt><span className={desk.weight}>{metric.weight}%</span><span className={desk.measureTitle}>{metric.label}</span></dt>
          <dd>{metric.observation}</dd>
        </div>)}
      </dl>
      <details className={desk.evidenceLinks}>
        <summary>Review the seven source comments</summary>
        <ul>{[
          ["pc2e95i", "Home-server playback"], ["pc2qdx6", "Plex workflow"], ["pc3rpdf", "Jellyfin and source access"],
          ["pc2k8s9", "Performance testing"], ["pc2w4gf", "Interest in trying the app"],
          ["pc4yyss", "Impact on directory owners"], ["pdsu42u", "Caching and monetization"],
        ].map(([id, label]) => <li key={id}><a className={desk.source} href={thread + "comment/" + id + "/"}>{label}</a></li>)}</ul>
      </details>
      <p className={desk.note}>The percentages are campaign priorities. Raw traffic carries 0% weight. This sample cannot support an overall engagement score. <Link className={desk.source} href="/council/dirhaven">See the mission record</Link>.</p>
    </section>
  );
}

function Bars({ rows, label }: { rows: { key: string; name: string; value: number | null; title: string }[]; label: string }) {
  const top = Math.max(1, ...rows.map(r => r.value ?? 0));
  return <div role="img" aria-label={`${label}. ${rows.filter(r => r.value).map(r => `${r.title}`).join(". ")}`}>
    <div className="hb-bars">{rows.map(r => <div key={r.key} title={r.title}>{r.value ? <b>{r.value.toLocaleString()}</b> : null}<i style={{ height: r.value ? `${Math.max(1.5, r.value / top * 84)}%` : 1, opacity: r.value ? 1 : .25 }} /></div>)}</div>
    <div className="hb-axis">{rows.map((r, i) => <span key={r.key} className={i % 4 ? "hb-odd" : undefined}>{i % 2 ? "" : r.name}</span>)}</div>
  </div>;
}

const CHANNEL_NAMES: Record<string, string> = { direct: "Typed or bookmarked", internal: "Inside the site", social: "Social", search: "Search engines", referral: "Other sites", email: "Email" };

export default function AnalyticsPage() {
  const [project, setProject] = useState("");
  const all = useSWR(["stats", ""], () => getStats());
  const { data, error, mutate } = useSWR(["stats", project], () => getStats(project), { keepPreviousData: true });
  const t = data?.totals;
  const hourName = (h: number) => `${h % 12 || 12}${h < 12 ? "a" : "p"}`;
  return (
    <div className="desk-page hb-page">
      <header className="desk-pagehead"><div><h1 className="desk-title">Analytics</h1>
        <p className="desk-subtitle">What your live posts did. X is the only connected channel that reports numbers.</p></div>
        {all.data && <label className="hb-field">Project<select value={project} onChange={e => setProject(e.target.value)}><option value="">All projects</option>
          {all.data.projects.map(p => <option key={p.project} value={p.project}>{p.name}</option>)}</select></label>}
      </header>
      {error && <PanelError error={error} onRetry={mutate} />}
      {!data && !error && <p className="desk-empty" role="status">Loading results…</p>}
      {data && t && <>
        <dl className="hb-ledger">
          <div><dt>Views</dt><dd>{t.views.toLocaleString()}</dd><small>{t.measured} of {t.live} live posts measured</small></div>
          <div><dt>Link clicks</dt><dd>{t.clicks.toLocaleString()}</dd></div><div><dt>Likes</dt><dd>{t.likes.toLocaleString()}</dd></div>
          <div><dt>Replies</dt><dd>{t.replies.toLocaleString()}</dd></div>
          <div><dt>Typical post</dt><dd>{t.median_views ?? "None"}</dd><small>views, the median{data.measured_at && `. Updated ${ago(data.measured_at)}`}</small></div>
        </dl>
        {t.measured > 0 && <>
          <section className="hb-section"><header><h2 className="desk-section-title">Views by week</h2><p>By the week each post went out</p></header>
            <Bars label="Views by week" rows={data.weeks.map(w => { const d = at(w.week + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric" }); return { key: w.week, name: d, value: w.views, title: `Week of ${d}: ${w.views} views, ${w.posts} posts, ${w.clicks} clicks` }; })} /></section>
          <section className="hb-section"><header><h2 className="desk-section-title">Typical views by hour</h2><p>New York time. One post in an hour is a hint, not a pattern</p></header>
            <Bars label="Median views by hour" rows={data.hours.map(h => ({ key: String(h.hour), name: hourName(h.hour), value: h.median_views === null ? null : Math.round(h.median_views), title: `${hourName(h.hour)}m: ${h.posts ? `${h.median_views} views, ${h.posts} posts` : "no posts"}` }))} /></section>
          <div className="hb-two">
            {!project && <section className="hb-section"><header><h2 className="desk-section-title">By project</h2></header><div className="hb-table"><table>
              <thead><tr><th scope="col">Project</th><th scope="col">Posts</th><th scope="col">Views</th><th scope="col">Typical</th><th scope="col">Clicks</th></tr></thead>
              <tbody>{data.projects.map(p => <tr key={p.project}><td>{p.name}</td><td>{p.posts}</td><td>{p.views.toLocaleString()}</td><td>{p.median_views}</td><td>{p.clicks}</td></tr>)}</tbody></table></div></section>}
            {data.site.channels && (!project || project === "dirhaven") && <section className="hb-section"><header><h2 className="desk-section-title">Visits to DirHaven</h2><p>{data.site.updated ? `Updated ${ago(data.site.updated)}` : ""}</p></header><div className="hb-table"><table>
              <thead><tr><th scope="col">Came from</th><th scope="col">Visits</th></tr></thead>
              <tbody>{Object.entries(data.site.channels).sort((a, b) => b[1] - a[1]).map(([k, n]) => <tr key={k}><td>{CHANNEL_NAMES[k] ?? k}</td><td>{n.toLocaleString()}</td></tr>)}</tbody></table></div></section>}
          </div>
          <section className="hb-section"><header><h2 className="desk-section-title">Best posts</h2><p>Clicks first, then views</p></header>
            {data.top.map(p => <PostRow key={p.id} post={p} onChange={() => void mutate()} />)}</section>
        </>}
        {t.measured === 0 && <p className="desk-empty" style={{ marginTop: 24 }}>No measured posts for this project yet.</p>}
        {project === "dirhaven" && <CommunityEvidence />}
      </>}
    </div>
  );
}
