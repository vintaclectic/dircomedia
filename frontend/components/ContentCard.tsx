"use client";

import { useState } from "react";
import { formatDistanceToNow } from "date-fns";
import useSWR from "swr";
import { getProjects } from "@/lib/api";
import type { Content } from "@/lib/types";
import { StatusBadge } from "./ui/StatusBadge";
import { PlatformChipGroup } from "./ui/PlatformChip";

type Action = (id: string) => void | Promise<unknown>;
interface ContentCardProps {
  content: Content;
  onPostNow?: Action;
  onSchedule?: Action;
  onApprove?: Action;
}

export function ContentCard({ content, onPostNow, onSchedule, onApprove }: ContentCardProps) {
  const { data: projects } = useSWR("projects", getProjects);
  const project = projects?.find(p => p.id === content.project_id);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(action: Action) {
    if (busy) return;
    setBusy(true); setError("");
    try { await action(content.id); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "This action failed."); }
    finally { setBusy(false); }
  }
  return (
    <article className="record">
      <div className="record-meta"><StatusBadge status={content.status} />{project && <span>{project.name}</span>}
        <span>{content.content_type}</span><time dateTime={content.created_at}>{formatDistanceToNow(new Date(content.created_at), { addSuffix: true })}</time></div>
      {content.title && <h3>{content.title}</h3>}{content.body && <p>{content.body}</p>}
      <PlatformChipGroup platforms={content.platforms} />
      {content.status === "pending_approval" && onApprove && <div className="record-actions"><button disabled={busy} className="desk-button sm" onClick={() => run(onApprove)}>Approve</button></div>}
      {content.status === "approved" && (onPostNow || onSchedule) && <div className="record-actions">
        {onPostNow && <button disabled={busy} className="desk-button primary sm" onClick={() => run(onPostNow)}>Post now</button>}
        {onSchedule && <button disabled={busy} className="desk-button sm" onClick={() => run(onSchedule)}>Schedule</button>}
      </div>}
      {error && <p className="desk-error" role="alert">{error}</p>}
    </article>
  );
}
