import type { Platform } from "@/lib/types";

const names: Record<Platform, string> = {
  twitter: "X", reddit: "Reddit", instagram: "Instagram", tiktok: "TikTok", pinterest: "Pinterest",
};
export function PlatformChip({ platform, size = "sm" }: { platform: Platform; size?: "sm" | "md" }) {
  return <span className={`desk-chip ${size}`}>{names[platform] ?? platform}</span>;
}
export function PlatformChipGroup({ platforms, size = "sm" }: { platforms: Platform[]; size?: "sm" | "md" }) {
  return <span className="record-platforms">{platforms.map(platform => <PlatformChip key={platform} platform={platform} size={size} />)}</span>;
}
