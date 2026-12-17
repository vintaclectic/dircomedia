"use client";

import Link from "next/link";
import { ExternalLink } from "lucide-react";
import type { Broadcast, BroadcastStatus } from "@/lib/types";

export const statusLabel: Record<BroadcastStatus, string> = {
  pending_approval: "Awaiting approval", scheduled: "Scheduled", approved: "Queued", posting: "Sending",
  posted: "Reported posted", partial: "Partial delivery", failed: "Failed", vetoed: "Vetoed",
};

export type Shelf = "new" | "pick" | "hold" | "rest" | "unsent";

export const shelfName: Record<Shelf, string> = {
  new: "New", pick: "Worth posting", hold: "On hold", rest: "Everything else", unsent: "Never sent",
};

export const shelfHint: Record<Shelf, string> = {
  new: "Drafts that arrived since the last sort.",
  pick: "A short list sorted out of the backlog. Check each claim is still true before approving.",
  hold: "The agent who wrote these asked to wait. Approving one sends it.",
  rest: "Older, repeated or internal drafts. Clear them together when you are ready.",
  unsent: "Approved before Nov 14, when a publisher fault stopped them going out. They will not send on their own.",
};

/** Sorting note left on a draft by the desk: results.desk = { shelf, note }. */
export function deskNote(row: Broadcast): { shelf?: string; note?: string } {
  const desk = row.results?.desk;
  return desk && typeof desk === "object" ? desk as { shelf?: string; note?: string } : {};
}

export function shelfOf(row: Broadcast): Shelf {
  if (row.status === "approved") return "unsent";
  if (row.source === "worklog-hold") return "hold";
  const shelf = deskNote(row).shelf;
  return shelf === "pick" || shelf === "rest" ? shelf : "new";
}

export function channelName(name: string) {
  return ({ twitter: "X", reddit: "Reddit", youtube: "YouTube", tiktok: "TikTok" } as Record<string, string>)[name] || name;
}

export function draftName(row: Broadcast) {
  return row.title || row.body?.split("\n")[0] || "Untitled broadcast";
}

export function projectName(slug: string) {
  return ({ dirhaven_app: "DirHaven App", dirhaven_rp: "DirHaven RP" } as Record<string, string>)[slug.replace(/-/g, "_")] || slug;
}

export function localDate(value: string) {
  const time = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + "Z");
  return Number.isNaN(time.getTime()) ? value : time.toLocaleString(undefined, {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit",
  });
}

export function BroadcastState({ status }: { status: BroadcastStatus }) {
  return <span className="rd-state" data-state={status}>{statusLabel[status] || status}</span>;
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export function Delivery({ row }: { row: Broadcast }) {
  return <ul className="rd-receipts">{row.platforms.map(platform => {
    const result = record(row.results?.[platform]);
    const links: { href: string; label: string }[] = [];
    if (platform === "twitter") {
      const id = record(result.data).id;
      if (typeof id === "string" && /^\d+$/.test(id)) links.push({ href: "https://x.com/i/web/status/" + id, label: "View post" });
    } else if (platform === "reddit") {
      for (const [sub, receipt] of Object.entries(result)) {
        const id = record(receipt).post_id;
        if (typeof id === "string" && /^[a-z0-9]+$/i.test(id)) links.push({ href: "https://redd.it/" + id, label: "r/" + sub });
      }
    }
    const error = typeof result.error === "string" ? result.error : null;
    return <li key={platform}><strong>{channelName(platform)}</strong>
      {links.map(link => <a className="rd-link" key={link.href} href={link.href} target="_blank" rel="noreferrer">{link.label}<ExternalLink size={12} /></a>)}
      {error && <span className="rd-failure">{error}</span>}
      {!error && !links.length && <span>{statusLabel[row.status]}{row.status === "posted" || row.status === "partial" ? " · No post link recorded" : ""}</span>}
    </li>;
  })}</ul>;
}

export function OpenDraft({ row }: { row: Broadcast }) {
  return <Link href={"/approvals#draft-" + encodeURIComponent(row.id)} className="rd-link">Review draft →</Link>;
}
