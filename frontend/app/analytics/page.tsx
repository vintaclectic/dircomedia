"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { getProjectSummary, getProjects, getStrategy } from "@/lib/api";
import { PanelError } from "@/components/ui/PanelError";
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
    <section className={desk.section} aria-labelledby="community-heading">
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
      <p className={desk.note}>The percentages are campaign priorities. Raw traffic carries 0% weight. This sample cannot support an overall engagement score. <Link className={desk.source} href="/council">See current evidence in the Council desk</Link>.</p>
    </section>
  );
}

export default function AnalyticsPage() {
  const { data: projects, error: projectError, mutate: refreshProjects } = useSWR("projects", getProjects);
  const [choice, setChoice] = useState("dirhaven_app");
  const selected = projects?.find(p => p.slug === choice) ?? projects?.[0];
  const slug = selected?.slug;
  const { data: summary, error: summaryError, mutate: refreshSummary } = useSWR(
    slug ? ["summary", slug] : null, ([, project]) => getProjectSummary(project)
  );
  const { data: strategy, error: strategyError, mutate: refreshStrategy } = useSWR(
    slug ? ["strategy", slug] : null, ([, project]) => getStrategy(project)
  );
  return (
    <div className="desk-page">
      <header className={`desk-pagehead ${desk.pageHead}`}>
        <div><h1 className="desk-title">Analytics</h1>
          <p className="desk-subtitle">Review community feedback alongside platform measurements.</p></div>
        {projects && projects.length > 0 && <label className={desk.controlLabel}>Project
          <select className={desk.select} value={slug} onChange={e => setChoice(e.target.value)}>
            {projects.map(p => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </select>
        </label>}
      </header>
      {projectError && <PanelError error={projectError} onRetry={refreshProjects} />}
      {!projects && !projectError && <p className={desk.state} role="status">Loading projects…</p>}
      {projects?.length === 0 && <div className="desk-empty"><h2>No projects available</h2><p>Analytics will appear here when a project is registered.</p></div>}
      {slug === "dirhaven_app" && <CommunityEvidence />}
      {slug && <>
        <section className={desk.section} aria-labelledby="platform-heading">
          <div className={desk.sectionHead}><h2 className="desk-section-title" id="platform-heading">Platform measurements</h2>
            {summary && <span className={desk.meta}>{summary.content_count} {summary.content_count === 1 ? "snapshot" : "snapshots"}</span>}</div>
          {summaryError && <PanelError error={summaryError} onRetry={refreshSummary} />}
          {!summary && !summaryError && <p role="status" className={desk.state}>Loading platform measurements…</p>}
          {summary && (summary.content_count > 0 ? <>
            <dl className={desk.metricRail}>
              {[
                ["Impressions", summary.total_impressions.toLocaleString()],
                ["Likes", summary.total_likes.toLocaleString()],
                ["Average engagement rate", summary.avg_engagement_rate.toLocaleString(undefined, { maximumFractionDigits: 1 }) + "%"],
                ["Most impressions", summary.top_platform === "twitter" ? "X" : summary.top_platform],
              ].map(([key, value]) => <div key={key}><dt className={desk.metricLabel}>{key}</dt><dd>{value}</dd></div>)}
            </dl>
            <p className={desk.note}>Totals combine stored platform snapshots. Repeated observations of the same post can overlap.</p>
          </> : <p className={desk.state}>No platform snapshots for this project. Impressions, likes, and engagement rate are unknown.</p>)}
        </section>
        <section className={desk.section} aria-labelledby="strategy-heading">
          <h2 className="desk-section-title" id="strategy-heading">Strategy notes</h2>
          {strategyError && <PanelError error={strategyError} onRetry={refreshStrategy} />}
          {!strategy && !strategyError && <p className={desk.state} role="status">Loading strategy notes…</p>}
          {strategy && <>
            {strategy.insights.length > 0 ? <ul className={desk.insights}>{strategy.insights.map((insight, i) => <li key={i}>{insight}</li>)}</ul> :
              <p className={desk.state}>No strategy notes for this project.</p>}
            {strategy.best_platforms.length > 0 && <div className={desk.platforms}><strong>Suggested platforms</strong>
              {strategy.best_platforms.map(p => <span key={p}>{p === "twitter" ? "X" : p}</span>)}</div>}
          </>}
        </section>
      </>}
    </div>
  );
}
