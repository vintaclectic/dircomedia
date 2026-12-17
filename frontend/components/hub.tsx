"use client";

import Link from "next/link";
import { useState } from "react";
import { CalendarClock, Check, Copy, ExternalLink } from "lucide-react";
import useSWR from "swr";
import { clearSlot, getCalendar, setSlot } from "@/lib/api";
import type { Metrics, Post, PostState } from "@/lib/types";
import { at, channel, clock, dayTime, fieldValue, said, shortDay } from "@/lib/when";

export const STATE: Record<PostState, string> = {
  waiting: "Waiting for you", held: "On hold", scheduled: "Scheduled", queued: "Sending", live: "Live",
  failed: "Failed", vetoed: "Vetoed", draft: "Draft", ready: "Approved",
};

export const State = ({ value }: { value: PostState }) => <span className="hb-state" data-state={value}>{STATE[value] ?? value}</span>;

export function Figures({ m }: { m: Metrics }) {
  return <dl className="hb-figures">{(["views", "clicks", "likes", "replies"] as const).map(k =>
    <div key={k}><dt>{m[k] === 1 ? k.replace("replies", "reply").replace(/s$/, "") : k}</dt><dd>{m[k].toLocaleString()}</dd></div>)}</dl>;
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [state, setState] = useState<"" | "done" | "no">("");
  return <button type="button" className="desk-button" onClick={async () => {
    try { await navigator.clipboard.writeText(text); setState("done"); } catch { setState("no"); }
    setTimeout(() => setState(""), 2500);
  }}>{state === "done" ? <Check size={14} /> : <Copy size={14} />}{state === "done" ? "Copied" : state === "no" ? "Select the text to copy" : label}</button>;
}

const CHANNELS = ["twitter", "discord", "telegram", "bluesky", "instagram", "tiktok", "youtube"];

/** Pick a time and channels for one post. Starts on the best open hour. */
export function SlotPicker({ post, start, onDone, onCancel }: {
  post: Pick<Post, "id" | "kind" | "platforms" | "media_url"> & { due_at?: string | null };
  start?: string; onDone: (at: string) => void; onCancel?: () => void;
}) {
  const { data } = useSWR("calendar", getCalendar);
  const [value, setValue] = useState(() => { const s = start ?? post.due_at; return s ? fieldValue(at(s)) : ""; });
  const ready = data?.channels ?? ["twitter"];
  const usable = CHANNELS.filter(c => ready.includes(c) && (post.media_url || !["instagram", "tiktok", "youtube"].includes(c)));
  const [picked, setPicked] = useState<string[] | null>(null);
  const wanted = picked ?? (post.platforms.filter(p => usable.includes(p)).length ? post.platforms.filter(p => usable.includes(p)) : usable.slice(0, 1));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const when = value || (data?.open_times[0] ? fieldValue(at(data.open_times[0].at)) : "");

  async function save() {
    if (!when || !wanted.length) { setProblem("Choose a time and at least one channel."); return; }
    setBusy(true); setProblem("");
    const iso = new Date(when).toISOString();
    try { await setSlot(post, iso, wanted); onDone(iso); }
    catch (e) { setProblem(said(e)); }
    finally { setBusy(false); }
  }
  return <div className="hb-picker">
    {data && data.open_times.length > 0 && <div className="hb-times" role="group" aria-label="Best open times">
      {data.open_times.slice(0, 4).map(t => <button type="button" key={t.at} className="hb-pill" aria-pressed={when === fieldValue(at(t.at))} onClick={() => setValue(fieldValue(at(t.at)))}>{dayTime(t.at)}</button>)}
    </div>}
    <div className="hb-pickrow">
      <label className="hb-field">Goes out<input type="datetime-local" value={when} min={fieldValue(new Date())} onChange={e => setValue(e.target.value)} /></label>
      <div className="hb-field" role="group" aria-label="Channels"><span>On</span><div className="hb-times">{usable.map(c => <button type="button" key={c} className="hb-pill" aria-pressed={wanted.includes(c)}
        onClick={() => setPicked(wanted.includes(c) ? wanted.filter(x => x !== c) : [...wanted, c])}>{channel(c)}</button>)}</div></div>
    </div>
    {problem && <p role="alert" className="hb-problem">{problem}</p>}
    <div className="hb-actions"><button type="button" className="desk-button primary" disabled={busy} onClick={() => void save()}><CalendarClock size={15} />{busy ? "Saving…" : "Schedule it"}</button>
      {onCancel && <button type="button" className="desk-button" onClick={onCancel}>Cancel</button>}</div>
  </div>;
}

/** One post, whatever table it came from. */
export function PostRow({ post, onChange, start }: { post: Post; onChange: () => void; start?: string }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const text = [post.title, post.body].filter(Boolean).join("\n\n");
  const links = Object.entries(post.live).filter(([, href]) => /^https?:/.test(href));
  const onReddit = post.platforms.length === 1 && post.platforms[0] === "reddit";
  const canPlan = ["waiting", "held", "ready", "scheduled", "draft"].includes(post.status) && !onReddit && !(post.format === "reel" && !post.media_url);
  async function unplan() {
    setBusy(true); setProblem("");
    try { await clearSlot(post.id); onChange(); } catch (e) { setProblem(said(e)); } finally { setBusy(false); }
  }
  const date = post.due_at ?? post.posted_at ?? post.created_at;
  return <article className="hb-post" data-state={post.status}>
    <div className="hb-stamp"><strong>{post.project_name}</strong><time dateTime={date}>{shortDay(date)}<br />{clock(date)}</time></div>
    <div className="hb-words">
      <div className="hb-tags"><State value={post.status} /><span>{(post.status === "live" && Object.keys(post.live).length ? Object.keys(post.live) : post.platforms).map(channel).join(", ")}</span>{post.format !== "text" && <span>{post.format}</span>}</div>
      {post.title && <h3>{post.title}</h3>}
      {post.body && (post.body.length > 320
        ? <details className="hb-long"><summary>{post.body.slice(0, 260).trimEnd()}… <em>Read all</em></summary><p>{post.body}</p></details>
        : <p>{post.body}</p>)}
      {post.note && <p className="hb-problem">{post.note}</p>}
      {post.status === "failed" && Object.entries(post.failed).slice(0, 2).map(([p, why]) => <p key={p} className="hb-problem">{channel(p)}: {why}</p>)}
      <div className="hb-actions">
        {links.map(([p, href]) => <a key={p} className="desk-text-link" href={href} target="_blank" rel="noreferrer">View on {channel(p)} <ExternalLink size={13} /></a>)}
        {canPlan && !open && <button type="button" className="desk-button" onClick={() => setOpen(true)}><CalendarClock size={14} />{post.status === "scheduled" ? "Move" : "Schedule"}</button>}
        {post.status === "scheduled" && <button type="button" className="desk-button" disabled={busy} onClick={() => void unplan()}>Take it off</button>}
        {post.kind === "broadcast" && (post.status === "waiting" || post.status === "held") && <Link className="desk-text-link" href={"/approvals#draft-" + post.id}>Review</Link>}
        {text && <CopyButton text={text} />}
      </div>
      {problem && <p role="alert" className="hb-problem">{problem}</p>}
      {open && <SlotPicker post={post} start={start} onCancel={() => setOpen(false)} onDone={() => { setOpen(false); onChange(); }} />}
    </div>
    {post.metrics && <Figures m={post.metrics} />}
  </article>;
}

/** Local hour 0..23 of `day` -> how good the data says that hour is, 0..1. */
export function heatOf(day: Date, hours: Record<string, number>) {
  const scores = Object.values(hours);
  const low = Math.min(...scores), high = Math.max(...scores);
  return (hour: number) => {
    const t = new Date(day.getFullYear(), day.getMonth(), day.getDate(), hour);
    const s = hours[String(t.getUTCHours())];
    return s === undefined || high === low ? 0 : 0.12 + 0.88 * (s - low) / (high - low);
  };
}

/** A day as 24 cells: warmer is a better hour, and a mark is something going out. */
export function HourTape({ day, hours, marks, onPick, picked }: {
  day: Date; hours: Record<string, number>; marks: { at: string; label: string; kind: "planned" | "idea" | "auto" | "sent" }[];
  onPick?: (at: Date) => void; picked?: string;
}) {
  const heat = heatOf(day, hours), now = Date.now();
  return <div className="hb-tape" role={onPick ? "group" : "img"} aria-label={`Hours on ${day.toDateString()}. ${marks.map(m => `${clock(m.at)} ${m.label}`).join(". ") || "Nothing planned."}`}>
    {Array.from({ length: 24 }, (_, h) => {
      const start = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h);
      const here = marks.filter(m => { const t = at(m.at); return t.toDateString() === day.toDateString() && t.getHours() === h; });
      const past = start.getTime() + 3600000 < now, isNow = !past && start.getTime() <= now;
      const name = clock(start), style = { "--heat": heat(h) } as React.CSSProperties;
      const title = [name, ...here.map(m => `${clock(m.at)} ${m.label}`)].join("\n");
      const inner = <span className="hb-marks" aria-hidden="true">{here.slice(0, 3).map((m, i) => <i key={i} data-kind={m.kind} />)}</span>;
      const props = { className: "hb-cell", style, title, "data-past": past || undefined, "data-now": isNow || undefined };
      return onPick
        ? <button type="button" key={h} {...props} disabled={past} aria-pressed={picked === start.toISOString()} aria-label={title.replace(/\n/g, ", ")}
            onClick={() => onPick(start)}>{inner}</button>
        : <span key={h} {...props}>{inner}</span>;
    })}
  </div>;
}

export const HourScale = () => <div className="hb-scale" aria-hidden="true">{["12 AM", "3 AM", "6 AM", "9 AM", "12 PM", "3 PM", "6 PM", "9 PM"].map(t => <span key={t}>{t}</span>)}</div>;
