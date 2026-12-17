export type ContentType = "text" | "image" | "video" | "reel";
export type ContentStatus =
  | "draft"
  | "pending_approval"
  | "approved"
  | "scheduled"
  | "posted"
  | "failed";
export type Platform = "twitter" | "tiktok" | "instagram" | "reddit" | "pinterest";

// ── OAuth connection wizard (YH9AE4D, 2026-08-12) ──
// These MUST mirror app/api/v1/oauth.py exactly. The backend derives status in
// one place (_derive_status) and the UI never recomputes it — if these two
// enums ever disagree, the dashboard lies about whether an account can post.

/** Platform keys the wizard manages, in canonical render order. */
export type ConnectPlatform =
  | "twitter" | "reddit" | "youtube" | "pinterest" | "instagram" | "tiktok";

/**
 * connected       — healthy, >3d of life left (or never expires)
 * expiring        — under 3 days; the worker will renew it, but show the clock
 * expired         — past expiry and not yet renewed
 * needs_reconnect — refresh failed permanently; only Vinta can fix it
 * disconnected    — no credential stored at all
 */
export type ConnectionStatus =
  | "connected" | "expiring" | "expired" | "needs_reconnect" | "disconnected";

/** 'oneclick' = full OAuth popup. 'manual' = guided paste (IG/TikTok gating). */
export type ConnectMode = "oneclick" | "manual";

export interface PlatformConnection {
  platform: ConnectPlatform;
  label: string;
  mode: ConnectMode;
  status: ConnectionStatus;
  account_name: string | null;
  expires_at: number | null;        // unix seconds, UTC
  expires_in_days: number | null;
  app_configured: boolean;          // developer app client id+secret present
  needs_reconnect: boolean;
  last_error: string | null;
  scopes: string | null;
  redirect_uri: string;             // exact string to register in the dev app
  authorization_hold?: string | null;
  developer_portal: string;
  docs_url: string;
}

export interface OAuthStartOut {
  authorize_url: string;
  state: string;
  expires_in: number;
}

export interface OAuthTestOut {
  ok: boolean;
  platform: string;
  account_name?: string | null;
  error?: string;
}

/** postMessage payload the OAuth popup sends its opener on completion. */
export interface OAuthPopupMessage {
  source: "dircomedia-oauth";
  ok: boolean;
  platform: string;
  message: string;
}

export interface Project {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  created_at: string;
}

export interface Content {
  id: string;
  project_id: string;
  content_type: ContentType;
  status: ContentStatus;
  title: string | null;
  body: string | null;
  media_url: string | null;
  platforms: Platform[];
  created_at: string;
}

export interface GenerateRequest {
  project_slug: string;
  content_type: ContentType;
  topic: string;
  platforms: Platform[];
  auto_approve: boolean;
}

export interface VideoJobOut {
  job_id: string;
  status: string;
  content_id?: string;
  message: string;
}

// ── Broadcast Spine (council decree 2026-07-04, Phase 1) ──
export type BroadcastStatus =
  | "pending_approval"
  | "scheduled"
  | "approved"
  | "posting"
  | "posted"
  | "partial"
  | "failed"
  | "vetoed";

export interface Broadcast {
  id: string;
  project_slug: string;
  kind: string;
  source: string;
  title: string | null;
  body: string | null;
  media_url: string | null;
  content_type: string;
  platforms: string[];
  mode: string;
  status: BroadcastStatus;
  results: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  updated_at: string | null;
}

// ── The hub: one shape for every post, the calendar, and the daily review ──
export type Metrics = { views: number; clicks: number; likes: number; replies: number; reposts: number };
export type PostState = "waiting" | "held" | "scheduled" | "queued" | "live" | "failed" | "vetoed" | "draft" | "ready";

export interface Post {
  id: string;
  kind: "broadcast" | "content";
  project: string;
  project_name: string;
  title: string | null;
  body: string | null;
  media_url: string | null;
  format: string;
  status: PostState;
  source: string;
  platforms: string[];
  live: Record<string, string>;
  failed: Record<string, string>;
  created_at: string;
  posted_at: string | null;
  due_at: string | null;
  note: string | null;
  metrics: Metrics | null;
}

export interface LibraryPage {
  total: number;
  offset: number;
  items: Post[];
  counts: { project: Record<string, number>; status: Record<string, number>; channel: Record<string, number> };
  names: Record<string, string>;
  stats: Metrics & { live: number; measured: number };
  measured_at: string | null;
}

export interface HubStats {
  totals: Metrics & { live: number; measured: number; median_views: number | null };
  weeks: { week: string; posts: number; views: number; clicks: number }[];
  hours: { hour: number; posts: number; median_views: number | null }[];
  projects: { project: string; name: string; posts: number; views: number; clicks: number; likes: number; median_views: number }[];
  top: Post[];
  site: { updated: string | null; channels: Record<string, number> | null; signups_x: number | null };
  measured_at: string | null;
}

export type AutoNext = { id: string; at: string; text: string };

export interface CalendarData {
  scheduled: Post[];
  missed: Post[];
  posted: Post[];
  auto: { on: boolean; next: AutoNext | null; alert: string | null };
  hours: Record<string, number>;
  open_times: { at: string; score: number }[];
  channels: string[];
  checked_at: string | null;
  running: boolean;
}

export interface Idea {
  id: string;
  kind: "x" | "reddit" | "reel";
  project: string;
  project_name: string;
  text: string;
  title?: string;
  community?: string | null;
  shots?: string[];
  voiceover?: string;
  tiktok?: string;
  seconds?: number;
  used: { id: string; at: string | null } | null;
}

export interface Brief {
  day: string;
  made_at: string;
  model: string | null;
  headline: string;
  recap: string;
  shipped: { project: string; name: string; rows: number; finished: number; public: string[]; other: string[] }[];
  numbers: {
    totals: Metrics;
    measured: number;
    change: Metrics | null;
    posted: Pick<Post, "id" | "project" | "project_name" | "body" | "live" | "failed" | "metrics">[];
    waiting: number;
    scheduled: number;
    failed: number;
    usual_views: { low: number; mid: number; high: number; posts: number } | null;
  };
  ideas: Idea[];
  angles: Record<string, string>;
  forecast: {
    day: string;
    do: { project: string; name: string; do: string }[];
    plan: { at: string; score: number; idea: string; project: string }[];
    already: { id: string; at: string; project_name: string; body: string | null }[];
    auto: AutoNext | null;
    hours: Record<string, number>;
  };
  notes: string[];
}

export type Receipt = { ok: boolean; why?: string; at?: string };
export interface DailyPage {
  brief: Brief | null;
  delivery: { telegram?: Receipt; email?: Receipt; tries?: number } | null;
  writing: boolean;
  hour: number;
  days: { day: string; headline: string }[];
}
