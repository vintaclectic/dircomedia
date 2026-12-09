"use client";

import Link from "next/link";
import { useState } from "react";
import useSWR from "swr";
import { approveContent, listContent, postNow } from "@/lib/api";
import { ContentCard } from "@/components/ContentCard";
import { PanelError } from "@/components/ui/PanelError";
import type { ContentStatus } from "@/lib/types";
import desk from "../editorial-views.module.css";

const filters: { value: ContentStatus | "all"; label: string }[] = [
  { value: "all", label: "All" }, { value: "draft", label: "Drafts" },
  { value: "pending_approval", label: "In review" }, { value: "approved", label: "Approved" },
  { value: "scheduled", label: "Scheduled" }, { value: "posted", label: "Posted" },
  { value: "failed", label: "Failed" },
];

export default function ContentPage() {
  const [filter, setFilter] = useState<ContentStatus | "all">("all");
  const { data, error, mutate } = useSWR(["content", filter], () =>
    listContent(filter === "all" ? { limit: 50 } : { status: filter, limit: 50 })
  );

  return (
    <div className="desk-page">
      <header className={`desk-pagehead ${desk.pageHead}`}>
        <div><h1 className="desk-title">Content library</h1>
          <p className="desk-subtitle">Read drafts, approve copy, and publish finished work.</p></div>
        <Link className="desk-button" href="/#compose">Open composer</Link>
      </header>
      <div className={desk.toolbar}>
        <div className={desk.filters} role="group" aria-label="Filter content by status">
          {filters.map(({ value, label }) => <button type="button" className={desk.filter} key={value}
            aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>)}
        </div>
        {data && <span className={desk.meta}>{data.length}{data.length === 50 ? " shown" : data.length === 1 ? " item" : " items"}</span>}
      </div>
      <section className={desk.section} aria-label="Content items" aria-busy={!data && !error}>
        {error && <PanelError error={error} onRetry={mutate} />}
        {!data && !error && <p className={desk.state} role="status">Loading content…</p>}
        {data?.length === 0 && <div className="desk-empty"><h2>No content in this view</h2>
          <p>{filter === "all" ? "Create a draft in the composer to start the library." : "Choose another status to see more items."}</p></div>}
        {data && data.length > 0 && <div className={desk.stack}>
          {data.map(item => <ContentCard key={item.id} content={item}
            onApprove={async id => { await approveContent(id); await mutate(); }}
            onPostNow={async id => { await postNow(id); await mutate(); }} />)}
        </div>}
      </section>
    </div>
  );
}
