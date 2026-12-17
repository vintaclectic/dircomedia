"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CalendarClock, Inbox, RefreshCw } from "lucide-react";
import useSWR, { useSWRConfig } from "swr";
import { getDaily, keepIdea, rewriteDaily } from "@/lib/api";
import { CopyButton, HourScale, HourTape } from "@/components/hub";
import { PanelError } from "@/components/ui/PanelError";
import type { Brief, DailyPage, Idea } from "@/lib/types";
import { at, clock, dateName, dayTime, said } from "@/lib/when";

const KIND = { x: "X post", reddit: "Reddit thread", reel: "Reel and TikTok" } as const;

function IdeaCard({ idea, day, best, onKept }: { idea: Idea; day: string; best?: string; onKept: () => void }) {
  const [text, setText] = useState(idea.text);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  async function keep(when?: string) {
    setBusy(true); setProblem("");
    try { await keepIdea(day, idea.id, { at: when, text }); onKept(); }
    catch (e) { setProblem(said(e)); } finally { setBusy(false); }
  }
  const script = [idea.title, ...(idea.shots ?? []).map((s, i) => `${i + 1}. ${s}`), `Voiceover: ${idea.voiceover}`, `Caption: ${idea.text}`, `For TikTok: ${idea.tiktok}`].join("\n");
  const soon = best && at(best).getTime() > Date.now() + 180000 ? best : undefined;
  return <article className="hb-idea" data-kind={idea.kind}>
    <header><strong>{idea.project_name}</strong><span>{idea.kind === "reddit" && idea.community ? `r/${idea.community}` : idea.kind === "reel" ? `Reel and TikTok, ${idea.seconds} seconds` : KIND[idea.kind]}</span></header>
    {idea.title && <h3>{idea.title}</h3>}
    {idea.kind === "reel" && <><ol>{idea.shots?.map((s, i) => <li key={i}>{s}</li>)}</ol>
      <p><strong>Say:</strong> {idea.voiceover}</p><p><strong>Caption:</strong> {idea.text}</p>{idea.tiktok && <p><strong>For TikTok:</strong> {idea.tiktok}</p>}</>}
    {idea.kind === "reddit" && <p>{idea.text}</p>}
    {idea.kind === "x" && (idea.used ? <p>{idea.text}</p> : <>
      <textarea aria-label={`${idea.project_name} post`} rows={5} value={text} onChange={e => setText(e.target.value)} />
      {text.length > 250 && <p className={text.length > 280 ? "hb-problem" : "hb-note"}>{text.length} of 280 characters</p>}</>)}
    {problem && <p role="alert" className="hb-problem">{problem}</p>}
    <div className="hb-actions">
      {idea.used ? <span className="hb-kept">{idea.used.at ? `Scheduled for ${dayTime(idea.used.at)}` : idea.kind === "x" ? "Waiting in approvals" : "Saved to the library"}</span> : <>
        {idea.kind === "x" && soon && <button type="button" className="desk-button primary" disabled={busy || text.length > 280} onClick={() => void keep(soon)}><CalendarClock size={15} />Schedule for {dayTime(soon)}</button>}
        <button type="button" className="desk-button" disabled={busy || (idea.kind === "x" && text.length > 280)} onClick={() => void keep()}><Inbox size={15} />{idea.kind === "x" ? "Send to approvals" : "Save to library"}</button>
      </>}
      <CopyButton text={idea.kind === "reel" ? script : idea.kind === "reddit" ? `${idea.title}\n\n${idea.text}` : text} label={idea.kind === "reel" ? "Copy script" : "Copy"} />
    </div>
  </article>;
}

function Delivered({ d }: { d: DailyPage["delivery"] }) {
  const names = { telegram: "Telegram", email: "email" } as const;
  const ok = (["telegram", "email"] as const).filter(c => d?.[c]?.ok), bad = (["telegram", "email"] as const).filter(c => d?.[c] && !d[c]!.ok);
  return <p className="hb-sent">
    {ok.length > 0 && `Sent to ${ok.map(c => names[c]).join(" and ")} at ${clock(d![ok[0]]!.at!)}.`}
    {bad.map(c => <span key={c} className="hb-problem"> {names[c][0].toUpperCase() + names[c].slice(1)} did not go through: {d![c]!.why}.</span>)}
    {!ok.length && !bad.length && "Not sent yet."}
  </p>;
}

function Review({ brief, page, refresh }: { brief: Brief; page: DailyPage; refresh: () => void }) {
  const [project, setProject] = useState("");
  const [kind, setKind] = useState<"" | Idea["kind"]>("");
  const n = brief.numbers, f = brief.forecast;
  const byId = Object.fromEntries(brief.ideas.map(i => [i.id, i]));
  const times = Object.fromEntries(f.plan.map(p => [p.idea, p.at]));
  const projects = Array.from(new Map(brief.ideas.map(i => [i.project, i.project_name])));
  const shown = brief.ideas.filter(i => (!project || i.project === project) && (!kind || i.kind === kind));
  const change = (k: "views" | "clicks" | "likes") => n.change ? `${n.change[k] >= 0 ? "+" : ""}${n.change[k].toLocaleString()} since the last review` : undefined;
  const marks = [
    ...f.plan.filter(p => !byId[p.idea]?.used).map(p => ({ at: p.at, label: byId[p.idea]?.project_name ?? "", kind: "idea" as const })),
    ...f.plan.filter(p => byId[p.idea]?.used?.at).map(p => ({ at: byId[p.idea].used!.at!, label: byId[p.idea].project_name, kind: "planned" as const })),
    ...f.already.map(p => ({ at: p.at, label: p.project_name, kind: "planned" as const })),
    ...(f.auto ? [{ at: f.auto.at, label: "Auto-poster", kind: "auto" as const }] : []),
  ];
  return <>
    <div className="hb-open"><h2 className="hb-headline">{brief.headline}</h2><div><p>{brief.recap}</p><Delivered d={page.delivery} /></div></div>
    <dl className="hb-ledger">
      <div><dt>Views on X</dt><dd>{n.totals.views.toLocaleString()}</dd>{n.change && <small>{change("views")}</small>}</div>
      <div><dt>Link clicks</dt><dd>{n.totals.clicks.toLocaleString()}</dd>{n.change && <small>{change("clicks")}</small>}</div>
      <div><dt>Posts that day</dt><dd>{n.posted.length}</dd></div>
      <div><dt>Drafts waiting</dt><dd>{n.waiting}</dd></div>
      {n.usual_views && <div><dt>Views to expect per post</dt><dd>{n.usual_views.low} to {n.usual_views.high}</dd><small>The middle half of the last {n.usual_views.posts}</small></div>}
    </dl>

    <section className="hb-section" aria-labelledby="tomorrow"><header><h2 id="tomorrow" className="desk-section-title">Plan for {dateName(f.day)}</h2><p>Warmer hours did better for you before</p></header>
      <HourTape day={new Date(f.day + "T12:00:00")} hours={f.hours} marks={marks} /><HourScale />
      <ul className="hb-plan">{f.plan.map(p => byId[p.idea] && <li key={p.idea}><time dateTime={p.at}>{clock(byId[p.idea].used?.at ?? p.at)}</time><strong>{byId[p.idea].project_name}</strong><span>{byId[p.idea].text}</span></li>)}
        {f.auto && <li><time dateTime={f.auto.at}>{clock(f.auto.at)}</time><strong>Auto-poster</strong><span>{f.auto.text}</span></li>}
        {f.do.map((d, i) => <li key={i}><time /><strong>{d.name}</strong><span>{d.do}</span></li>)}</ul>
      {brief.notes.map((x, i) => <p key={i} className="hb-note">{x}</p>)}
    </section>

    <section className="hb-section" aria-labelledby="ideas"><header><h2 id="ideas" className="desk-section-title">Ready to use</h2><p>Nothing here posts until you choose it</p></header>
      <div className="hb-controls" style={{ marginBottom: 12 }} role="group" aria-label="Filter by project">
        <button type="button" className="hb-pill" aria-pressed={!project} onClick={() => setProject("")}>All projects</button>
        {projects.map(([k, name]) => <button type="button" key={k} className="hb-pill" aria-pressed={project === k} onClick={() => setProject(k)}>{name}</button>)}</div>
      <div className="hb-controls" style={{ marginBottom: 20 }} role="group" aria-label="Filter by format">
        <button type="button" className="hb-pill" aria-pressed={!kind} onClick={() => setKind("")}>All formats</button>
        {(["x", "reddit", "reel"] as const).map(k => <button type="button" key={k} className="hb-pill" aria-pressed={kind === k} onClick={() => setKind(k)}>{KIND[k]}</button>)}</div>
      {project && brief.angles[project] && <p className="hb-note" style={{ marginBottom: 18 }}>{brief.angles[project]}</p>}
      {shown.length ? <div className="hb-ideas">{shown.map(i => <IdeaCard key={brief.made_at + i.id} idea={i} day={brief.day} best={times[i.id]} onKept={refresh} />)}</div>
        : <p className="desk-empty">No ideas of that kind in this review.</p>}
    </section>

    <section className="hb-section" aria-labelledby="shipped"><header><h2 id="shipped" className="desk-section-title">What shipped</h2></header>
      {brief.shipped.length ? <div className="hb-shipped">{brief.shipped.map(g => <section key={g.project}><h3>{g.name}<span>{g.finished} finished</span></h3>
        {g.public.slice(0, 4).map((p, i) => <p key={i}>{p}</p>)}
        {g.public.length > 4 && <details><summary>{g.public.length - 4} more public updates</summary>
          <ul>{g.public.slice(4).map((p, i) => <li key={i}>{p}</li>)}</ul></details>}
        {!g.public.length && <p className="hb-note">Nothing the public would notice.</p>}
        {g.other.length > 0 && <details><summary>Behind the scenes</summary><ul>{g.other.map((o, i) => <li key={i}>{o}</li>)}</ul></details>}</section>)}</div>
        : <p className="desk-empty">The Work Journal has no entries for this day.</p>}
    </section>
  </>;
}

function DailyReview() {
  const day = useSearchParams().get("day") ?? "";
  const router = useRouter();
  const { mutate: touch } = useSWRConfig();
  const { data, error, mutate } = useSWR(["daily", day], () => getDaily(day), { refreshInterval: d => (d?.writing ? 8000 : 120000), keepPreviousData: true });
  const [problem, setProblem] = useState("");
  const [asked, setAsked] = useState(false);
  async function rewrite() {
    setProblem(""); setAsked(true);
    try { await rewriteDaily(); setTimeout(() => void mutate(), 4000); } catch (e) { setProblem(said(e)); } finally { setTimeout(() => setAsked(false), 5000); }
  }
  const writing = data?.writing || asked, hour = data ? new Date(2000, 0, 1, data.hour).toLocaleTimeString("en-US", { hour: "numeric" }) : "";
  return <div className="desk-page hb-page">
    <header className="desk-pagehead"><div><h1 className="desk-title">Daily review</h1>
      <p className="desk-subtitle">{data?.brief ? dateName(data.brief.day, { weekday: "long", month: "long", day: "numeric", year: "numeric" }) : "What shipped, how posts did, and what to say tomorrow."}{data && `. Written at ${hour} New York time, every day.`}</p></div>
      <div className="hb-controls">
        {data && data.days.length > 1 && <label className="hb-field">Day<select value={data.brief?.day} onChange={e => router.push(`/council?day=${e.target.value}`)}>{data.days.map(d => <option key={d.day} value={d.day}>{dateName(d.day, { weekday: "short", month: "short", day: "numeric" })}</option>)}</select></label>}
        <button type="button" className="desk-button" style={{ alignSelf: "flex-end" }} disabled={writing} onClick={() => void rewrite()}><RefreshCw size={15} />{writing ? "Writing, about two minutes" : data?.brief ? "Write the latest again" : "Write it now"}</button>
      </div></header>
    {problem && <p role="alert" className="desk-error">{problem}</p>}
    {error && <PanelError error={error} onRetry={mutate} />}
    {!data && !error && <p role="status" className="desk-empty">Loading the review…</p>}
    {data && !data.brief && <p className="desk-empty">{writing ? "The first review is being written. It will appear here in a minute or two." : `The first review arrives tonight at ${hour} New York time.`}</p>}
    {data?.brief && <Review key={data.brief.day + data.brief.made_at} brief={data.brief} page={data} refresh={() => { void mutate(); void touch("calendar"); }} />}
    <p className="hb-section"><Link className="desk-text-link" href="/council/dirhaven">DirHaven mission record</Link></p>
  </div>;
}

export default function Page() {
  return <Suspense><DailyReview /></Suspense>;
}
