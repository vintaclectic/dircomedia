"use client";

import { ExternalLink } from "lucide-react";
import { getSuggestedSubreddits, type SuggestedSubreddit } from "@/lib/api";
import useSWR from "swr";
import type { Broadcast } from "@/lib/types";

function formatNumber(n: number): string {
  if (n >= 1000000) return (n / 1000000).toFixed(1) + "M";
  if (n >= 1000) return (n / 1000).toFixed(1) + "K";
  return n.toString();
}

function getRedditSubmitUrl(subreddit: string, title: string, body: string): string {
  const params = new URLSearchParams({
    title,
    text: body,
    tosAgree: "on",
  });
  return `https://reddit.com/r/${subreddit}/submit?${params.toString()}`;
}

export function SubredditSuggestions({ row }: { row: Broadcast }) {
  const { data, error, isLoading } = useSWR(
    row.platforms.includes("reddit") ? ["subreddit-suggestions", row.id] : null,
    ([, id]) => getSuggestedSubreddits(id),
    { revalidateOnFocus: false }
  );

  if (!row.platforms.includes("reddit")) return null;

  if (isLoading) {
    return (
      <details className="rd-suggestions">
        <summary>Suggested subreddits (loading…)</summary>
        <p className="rd-small">Finding relevant communities…</p>
      </details>
    );
  }

  if (error) {
    return (
      <details className="rd-suggestions">
        <summary>Suggested subreddits</summary>
        <p className="rd-small">Could not fetch suggestions</p>
      </details>
    );
  }

  const subs = data?.suggested_subreddits || [];
  if (subs.length === 0) {
    return (
      <details className="rd-suggestions">
        <summary>Suggested subreddits</summary>
        <p className="rd-small">No matching communities found</p>
      </details>
    );
  }

  return (
    <details className="rd-suggestions">
      <summary>Suggested subreddits ({subs.length})</summary>
      <ul className="rd-subreddits">
        {subs.map((sub: SuggestedSubreddit) => {
          const submitUrl = getRedditSubmitUrl(sub.name, row.title || "", row.body || "");
          return (
            <li key={sub.name}>
              <div className="rd-sub-info">
                <strong>r/{sub.name}</strong>
                {typeof sub.subscribers === "number" && <span className="rd-sub-size">{formatNumber(sub.subscribers)} members</span>}
              </div>
              {sub.public_description && <p className="rd-sub-desc">{sub.public_description}</p>}
              <a className="rd-link" href={submitUrl} target="_blank" rel="noreferrer">
                Post here <ExternalLink size={12} />
              </a>
            </li>
          );
        })}
      </ul>
    </details>
  );
}
