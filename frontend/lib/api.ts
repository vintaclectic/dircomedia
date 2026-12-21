import type {
  Project,
  Content,
  GenerateRequest,
  VideoJobOut,
  Broadcast,
  PlatformConnection,
  OAuthStartOut,
  OAuthTestOut,
  LibraryPage,
  HubStats,
  CalendarData,
  DailyPage,
  Idea,
  Post,
} from "./types";

const BASE = process.env.NEXT_PUBLIC_API_URL || "";

// NOTE (2026-08-21): The gateway attaches Authorization server-side after session
// verification (SFM8BJE). The browser NEVER carries the owner token — it would be
// inlined into client JS chunks and shipped publicly. Credentials=include so the
// HttpOnly session cookie rides along; the gateway turns that into a bearer token.
function authHeaders(): Record<string, string> {
  return {}; // gateway handles auth; browser sends session cookie only
}

/**
 * ApiError — the typed failure every panel can render (H3442HM, 2026-08-25).
 *
 * Before this, request() threw a bare Error and every SWR panel ignored the
 * error channel entirely, so a total data outage (gateway down, 500s, the
 * localhost:8000 build-time leak of HB6H3YW) rendered EXACTLY like "no content
 * yet" — an empty state with a friendly headline. That is why days of outage
 * went unnoticed. A failure must never be able to masquerade as emptiness.
 *
 * `status === 0` means the request never got an HTTP reply at all (DNS,
 * refused connection, offline, CORS) — the signature of a wrong API base.
 */
function saidBy(body: string): string | null {
  try {
    const detail = JSON.parse(body).detail;
    return typeof detail === "string" ? detail : null;
  } catch { return null; }
}

export class ApiError extends Error {
  readonly status: number;
  readonly path: string;
  readonly body: string;

  constructor(status: number, path: string, body: string) {
    super(
      status === 0
        ? `Couldn't reach the API (${path})`
        : saidBy(body) ?? `API ${status} on ${path}${body ? `: ${body.slice(0, 300)}` : ""}`
    );
    this.name = "ApiError";
    this.status = status;
    this.path = path;
    this.body = body;
  }

  /** True when the browser never reached a server — network/base-URL class. */
  get unreachable() {
    return this.status === 0;
  }

  /** Short human line for a panel banner. Never leaks a stack trace. */
  get headline() {
    if (this.status === 0) return "Couldn't reach the API";
    if (this.status === 401 || this.status === 403) return "Session expired";
    if (this.status === 404) return "Endpoint not found";
    if (this.status >= 500) return "The API returned an error";
    return `Request failed (${this.status})`;
  }

  get detail() {
    if (this.status === 0)
      return "The dashboard could not connect. The gateway may be down, or this build is pointed at the wrong API base.";
    if (this.status === 401 || this.status === 403)
      return "Sign in again to continue.";
    return this.body ? saidBy(this.body) ?? this.body.slice(0, 300) : `HTTP ${this.status} from ${this.path}`;
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...options,
      credentials: "include", // send HttpOnly session cookie
      headers: { "Content-Type": "application/json", ...authHeaders(), ...options?.headers },
    });
  } catch (e) {
    // fetch() only rejects when no HTTP response happened at all.
    throw new ApiError(0, path, e instanceof Error ? e.message : String(e));
  }
  if (!res.ok) {
    const error = await res.text().catch(() => "");
    throw new ApiError(res.status, path, error);
  }
  return res.json();
}

// Projects
export const getProjects = () => request<Project[]>("/api/v1/projects/");
export const getProject = (slug: string) => request<Project>(`/api/v1/projects/${slug}`);
export const seedProjects = () => request("/api/v1/projects/seed", { method: "POST" });

// Content
export const generateContent = (body: GenerateRequest) =>
  request<Content>("/api/v1/content/generate", { method: "POST", body: JSON.stringify(body) });

export const listContent = (params?: {
  project_slug?: string;
  status?: string;
  limit?: number;
}) => {
  const qs = new URLSearchParams(params as Record<string, string>).toString();
  return request<Content[]>(`/api/v1/content/${qs ? `?${qs}` : ""}`);
};

export const getContent = (id: string) => request<Content>(`/api/v1/content/${id}`);
export const approveContent = (id: string) =>
  request<Content>(`/api/v1/content/${id}/approve`, { method: "PATCH" });

// Video
export const generateHypeClip = (body: {
  project_slug: string;
  description: string;
  duration?: number;
  style?: string;
  platforms?: string[];
}) =>
  request<VideoJobOut>("/api/v1/video/hype-clip", {
    method: "POST",
    body: JSON.stringify(body),
  });

export const getVideoJob = (jobId: string) =>
  request<VideoJobOut>(`/api/v1/video/job/${jobId}`);

export const uploadRecording = async (
  file: File,
  projectSlug: string,
  platforms: string[]
): Promise<VideoJobOut> => {
  const form = new FormData();
  form.append("file", file);
  form.append("project_slug", projectSlug);
  form.append("platforms", platforms.join(","));
  const path = "/api/v1/video/process-recording";
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      method: "POST",
      credentials: "include", // send session cookie
      // no Content-Type header for FormData — browser sets multipart/form-data with boundary
      body: form,
    });
  } catch (e) {
    throw new ApiError(0, path, e instanceof Error ? e.message : String(e));
  }
  if (!res.ok) throw new ApiError(res.status, path, await res.text().catch(() => ""));
  return res.json();
};

// Distribution
export const postNow = (contentId: string, platforms?: string[]) =>
  request("/api/v1/distribution/post-now", {
    method: "POST",
    body: JSON.stringify({ content_id: contentId, platforms }),
  });

// The calendar. A composer draft becomes a broadcast the first time it gets a time.
export const getCalendar = () => request<CalendarData>("/api/v1/distribution/schedule");
export const setSlot = (post: Pick<Post, "id" | "kind">, at: string, platforms?: string[]) =>
  post.kind === "content"
    ? request("/api/v1/distribution/schedule", { method: "POST", body: JSON.stringify({ content_id: post.id, scheduled_at: at, platforms }) })
    : request(`/api/v1/distribution/schedule/${post.id}`, { method: "PUT", body: JSON.stringify({ at, platforms }) });
export const clearSlot = (id: string) => request(`/api/v1/distribution/schedule/${id}`, { method: "DELETE" });

// Library and results
export const getLibrary = (params: Record<string, string | number>) =>
  request<LibraryPage>(`/api/v1/library/?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "").map(([k, v]) => [k, String(v)]))}`);
export const getStats = (project = "") => request<HubStats>(`/api/v1/library/stats?project=${encodeURIComponent(project)}`);

// Daily review
export const getDaily = (day = "") => request<DailyPage>(`/api/v1/daily/?day=${encodeURIComponent(day)}`);
export const rewriteDaily = () => request("/api/v1/daily/run", { method: "POST" });
export const keepIdea = (day: string, id: string, body: { at?: string; text?: string }) =>
  request<Idea>(`/api/v1/daily/${day}/ideas/${id}`, { method: "POST", body: JSON.stringify(body) });

// Broadcast Spine (approve-first loop — council decree 2026-07-04)
export const listPendingBroadcasts = () =>
  request<Broadcast[]>("/api/v1/broadcast/pending");

export const getBroadcast = (id: string) =>
  request<Broadcast>(`/api/v1/broadcast/${encodeURIComponent(id)}`);

export const listBroadcasts = (limit = 50) =>
  request<Broadcast[]>(`/api/v1/broadcast/?limit=${limit}`);

export const approveBroadcast = (id: string) =>
  request<Broadcast>(`/api/v1/broadcast/${id}/approve`, { method: "POST" });

export const vetoBroadcast = (id: string) =>
  request<Broadcast>(`/api/v1/broadcast/${id}/veto`, { method: "POST" });

export type Autopilot = { on: boolean; next: { id: string; at: string; text: string } | null; ready: number | null; alert: string | null };
export const getAutopilot = () => request<Autopilot>("/api/v1/broadcast/autopilot");
export const setAutopilot = (on: boolean) =>
  request<Autopilot>("/api/v1/broadcast/autopilot", { method: "POST", body: JSON.stringify({ on }) });

export type SuggestedSubreddit = { name: string; url: string; subscribers: number | null; public_description: string; source?: "reddit" | "topic" };
export const getSuggestedSubreddits = (id: string) =>
  request<{ suggested_subreddits: SuggestedSubreddit[] }>(`/api/v1/broadcast/${id}/suggested_subreddits`);

export const listUnsentBroadcasts = () =>
  request<Broadcast[]>("/api/v1/broadcast/unsent");

export const vetoBroadcasts = (ids: string[]) =>
  request<{ vetoed: number; skipped: number }>("/api/v1/broadcast/veto-batch", { method: "POST", body: JSON.stringify({ ids }) });

// Connection health (Phase 2 — the rail)
export type PlatformHealth = { configured: boolean | null; live: boolean | null; error?: string };
export const getConnectionHealth = () =>
  request<Record<string, PlatformHealth>>("/api/v1/distribution/health");

// ── OAuth connection wizard (YH9AE4D, 2026-08-12) ──
export const getConnections = () =>
  request<PlatformConnection[]>("/api/v1/oauth/status");

export const getEncryptionStatus = () =>
  request<{ configured: boolean }>("/api/v1/oauth/encryption-status");

export const startOAuth = (platform: string) =>
  request<OAuthStartOut>(`/api/v1/oauth/${platform}/start`);

export const saveAppCredentials = (platform: string, clientId: string, clientSecret: string) =>
  request<{ saved: boolean; app_configured: boolean }>(`/api/v1/oauth/${platform}/app`, {
    method: "POST",
    body: JSON.stringify({ client_id: clientId, client_secret: clientSecret }),
  });

export const saveManualToken = (
  platform: string,
  body: { access_token: string; refresh_token?: string; expires_in_days?: number }
) =>
  request<{ connected: boolean; account_name: string | null; expires_at: number | null }>(
    `/api/v1/oauth/${platform}/manual-token`,
    { method: "POST", body: JSON.stringify(body) }
  );

export const testConnection = (platform: string) =>
  request<OAuthTestOut>(`/api/v1/oauth/${platform}/test`, { method: "POST" });

export const refreshConnection = (platform: string) =>
  request<{ ok: boolean; expires_at: number | null; expires_in_days: number | null }>(
    `/api/v1/oauth/${platform}/refresh`,
    { method: "POST" }
  );

export const disconnectPlatform = (platform: string) =>
  request<{ disconnected: boolean }>(`/api/v1/oauth/${platform}`, { method: "DELETE" });
