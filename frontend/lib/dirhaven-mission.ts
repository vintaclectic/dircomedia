import { readFile } from "node:fs/promises";
import path from "node:path";

type Review = { reviewer: string; finding: string };
type Candidate = { name: string; copy: string; decision: string; action?: string };
type Evidence = { label: string; url: string };
export type Publication = {
  project: string; platform: string; status: string; post_id: string; title: string; author: string; community: string;
  published_at: string; publisher: string; receipt_id: string; permalink: string; insights: string; observations: string[];
};
export type Mission = {
  original_publication?: Publication;
  brand: string; mission: string; phase: string; reviewed_at: string;
  reviews: Review[]; decisions: string[]; candidates: Candidate[];
  selected_broadcast_id: string | null; evidence: Evidence[]; feedback_summary: string;
};

function matches(value: unknown, keys: string[]): boolean {
  return !!value && typeof value === "object" &&
    keys.every(key => typeof (value as Record<string, unknown>)[key] === "string");
}
function missionRecord(value: unknown): value is Mission {
  if (!matches(value, ["brand","mission","phase","reviewed_at","feedback_summary"])) return false;
  const data = value as Record<string, unknown>;
  if (data.original_publication !== undefined) {
    const p = data.original_publication as Partial<Publication> | null;
    if (!p || !matches(p, ["project","platform","status","post_id","title","author","community","published_at","publisher","receipt_id","permalink","insights"]) ||
        !Array.isArray(p.observations) || !p.observations.every(item => typeof item === "string") ||
        !p.permalink?.startsWith("https://www.reddit.com/r/") || !p.insights?.startsWith("https://www.reddit.com/poststats/")) return false;
  }
  return (data.selected_broadcast_id === null || typeof data.selected_broadcast_id === "string") &&
    Array.isArray(data.reviews) && data.reviews.every(row => matches(row, ["reviewer","finding"])) &&
    Array.isArray(data.candidates) && data.candidates.every(row => matches(row, ["name","copy","decision"])) &&
    Array.isArray(data.decisions) && data.decisions.every(row => typeof row === "string") &&
    Array.isArray(data.evidence) && data.evidence.every(row => matches(row, ["label","url"]));
}

export async function loadMission(): Promise<Mission | null> {
  // Read one owner-designated record. User input never chooses a filesystem path.
  const dir = process.env.DIRCOMEDIA_CAMPAIGNS_DIR || "/home/vinta/dircomedia/campaigns";
  let raw: string;
  try {
    raw = await readFile(path.join(dir, "dirhaven_mission.json"), "utf8");
  } catch (err) {
    if ((err as NodeJS.ErrnoException).code === "ENOENT") return null;
    throw new Error("The mission record could not be read.");
  }
  let parsed: unknown;
  try { parsed = JSON.parse(raw); } catch { throw new Error("The mission record contains invalid JSON."); }
  if (!missionRecord(parsed)) throw new Error("The mission record contains invalid fields.");
  // The learning worker writes this separately so campaign reviews and feedback
  // can be updated independently. The mission carries its last filed summary.
  try {
    const latest: unknown = JSON.parse(await readFile(path.join(dir, "dirhaven_feedback.json"), "utf8"));
    if (matches(latest, ["feedback_summary"])) {
      const summary = (latest as { feedback_summary: string }).feedback_summary.trim();
      if (summary) return { ...parsed, feedback_summary: summary };
    }
  } catch {
    // A missing or malformed feedback file leaves the filed summary in place.
  }
  return parsed;
}

