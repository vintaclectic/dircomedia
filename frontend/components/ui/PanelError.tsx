"use client";

import { useState } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { ApiError } from "@/lib/api";

/**
 * PanelError — the banner that makes a broken fetch impossible to mistake for
 * an empty list (H3442HM, 2026-08-25).
 *
 * Why this exists: the HB6H3YW build-time localhost leak took every panel's
 * data to zero, and because SWR's `error` channel was ignored, each panel
 * rendered its friendly empty state ("EMPTY STAGE", "NOTHING HERE", "CLEAR
 * QUEUE"). A total outage was visually identical to a quiet week. Now every
 * data panel renders THIS instead when the fetch failed, and the empty state
 * is only ever reached on a genuine 200-with-zero-rows.
 *
 * No-Collision Law: this is an in-flow block, never absolute/fixed. It owns a
 * defined box, wraps long provider text with overflow-wrap + a line clamp, and
 * grows downward only — it can never land on top of a neighbour at any width.
 */
export function PanelError({
  error,
  onRetry,
  compact = false,
}: {
  error: unknown;
  onRetry?: () => void | Promise<unknown>;
  compact?: boolean;
}) {
  const [retrying, setRetrying] = useState(false);

  const api = error instanceof ApiError ? error : null;
  const headline = api ? api.headline : "Something went wrong";
  const detail = api
    ? api.detail
    : error instanceof Error
    ? error.message
    : String(error ?? "Unknown error");

  const retry = async () => {
    if (!onRetry || retrying) return;
    setRetrying(true);
    try {
      await onRetry();
    } finally {
      setRetrying(false);
    }
  };

  return (
    <div role="alert" className="desk-error panel-failure" style={compact ? { padding: "12px 14px" } : undefined}>
      <AlertTriangle size={17} aria-hidden />
      <div><strong>{headline}</strong><p>{detail}</p>
        {onRetry && <button type="button" className="desk-button sm" onClick={retry} disabled={retrying}>
          <RefreshCw size={12} aria-hidden />{retrying ? "Retrying…" : "Retry"}
        </button>}
      </div>
    </div>
  );
}
