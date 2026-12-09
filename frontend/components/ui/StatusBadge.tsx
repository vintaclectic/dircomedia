import type { ContentStatus } from "@/lib/types";

const labels: Record<ContentStatus, string> = {
  draft: "Draft", pending_approval: "In review", approved: "Approved", scheduled: "Scheduled", posted: "Posted", failed: "Failed",
};
export function StatusBadge({ status }: { status: ContentStatus }) {
  return <span className={`status-badge ${status}`}>{labels[status] ?? status}</span>;
}
