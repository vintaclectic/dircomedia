"use client";

import type { Platform } from "@/lib/types";

const PLATFORMS: { key: Platform; label: string }[] = [
  { key: "twitter", label: "X" },
  { key: "tiktok", label: "TikTok" },
  { key: "instagram", label: "Instagram" },
  { key: "reddit", label: "Reddit" },
];

export function PlatformGrid({ value, onChange }: { value: Platform[]; onChange: (platforms: Platform[]) => void }) {
  return <div className="desk-chooser" role="group" aria-label="Platforms">
    {PLATFORMS.map(({ key, label }) => <button key={key} type="button"
      aria-pressed={value.includes(key)}
      onClick={() => onChange(value.includes(key) ? value.filter(p => p !== key) : [...value, key])}>
      {label}
    </button>)}
  </div>;
}
