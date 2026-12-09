"use client";

import useSWR from "swr";
import { getProjects } from "@/lib/api";
import { PanelError } from "@/components/ui/PanelError";

export const PROJECT_COLORS: Record<string, string> = {
  dirco: "#264ea2", "dirhaven-rp": "#9a3035", "dirhaven-app": "#31684f",
  dirmegle: "#9d461d", medaled: "#825c1f", agentis: "#64418c", vintinuum: "#923f68",
};

export function ProjectSelector({ value, onChange }: { value: string; onChange: (slug: string) => void }) {
  const { data: projects, error, mutate } = useSWR("projects", getProjects);
  if (error && !projects) return <PanelError error={error} onRetry={() => mutate()} compact />;
  if (!projects) return <p role="status">Loading projects…</p>;

  return <div className="desk-chooser" role="group" aria-label="Project">
    {projects.map(project => <button key={project.slug} type="button"
      aria-pressed={value === project.slug} onClick={() => {
        onChange(project.slug);
        document.body.setAttribute("data-project", project.slug);
      }}>{project.name}</button>)}
  </div>;
}
