"use client";

import Link from "next/link";
import { ExternalLink } from "lucide-react";
import type { Broadcast, BroadcastStatus } from "@/lib/types";

export const statusLabel: Record<BroadcastStatus, string> = {
  pending_approval: "Awaiting approval", approved: "Queued", posting: "Sending",
  posted: "Reported posted", partial: "Partial delivery", failed: "Failed", vetoed: "Vetoed",
};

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
