"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Menu, X, SlidersHorizontal } from "lucide-react";
import { ThemeSwitch } from "@/components/ThemeSwitch";

const sections = [
  ["/", "Desk"], ["/council", "Daily review"], ["/approvals", "Approvals"], ["/schedule", "Calendar"],
  ["/content", "Library"], ["/analytics", "Analytics"], ["/video", "Video"],
] as const;

export function WorkspaceNav() {
  const path = usePathname();
  const [expanded, setExpanded] = useState(false);
  const [date, setDate] = useState("");
  useEffect(() => {
    const refresh = () => setDate(new Date().toLocaleDateString("en-US", {
      weekday: "long", month: "long", day: "numeric", year: "numeric",
    }));
    refresh();
    const timer = setInterval(refresh, 60000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => { setExpanded(false); }, [path]);
  const settingsActive = path.startsWith("/settings") || path.startsWith("/setup");
  return (
    <header className="press-header">
      <div className="press-mast">
        <Link href="/" aria-label="DirCo Media campaign desk" className="press-name">
          <span className="press-mark" aria-hidden="true"><i /><i /><i /></span>
          <span>DirCo <em>Media</em></span>
        </Link>
        <div className="mast-tools">
          <span className="mast-date">{date}</span>
          <ThemeSwitch />
          <Link className="mast-settings" href="/settings" aria-current={settingsActive ? "page" : undefined}><SlidersHorizontal size={15} /><span>Settings</span></Link>
          <button type="button" className="menu-toggle" aria-label={expanded ? "Close navigation" : "Open navigation"} aria-controls="workspace-navigation" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            {expanded ? <X size={21} /> : <Menu size={21} />}
          </button>
        </div>
      </div>
      <nav id="workspace-navigation" aria-label="Workspace" className={`press-nav${expanded ? " expanded" : ""}`}>
        {sections.map(([href, label]) => <Link key={href} href={href} aria-current={(href === "/" ? path === "/" : path.startsWith(href)) ? "page" : undefined} onClick={() => setExpanded(false)}>{label}</Link>)}
      </nav>
    </header>
  );
}
