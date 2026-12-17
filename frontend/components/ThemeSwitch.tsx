"use client";

import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";

export function ThemeSwitch() {
  const [dark, setDark] = useState<boolean | null>(null);
  useEffect(() => {
    setDark(document.documentElement.dataset.theme === "dark");
    const device = matchMedia("(prefers-color-scheme: dark)");
    const follow = () => { if (!localStorage.getItem("theme")) apply(device.matches, false); };
    device.addEventListener("change", follow);
    return () => device.removeEventListener("change", follow);
  }, []);
  function apply(next: boolean, remember = true) {
    document.documentElement.dataset.theme = next ? "dark" : "light";
    if (remember) localStorage.setItem("theme", next ? "dark" : "light");
    setDark(next);
  }
  return <button type="button" className="hb-theme" aria-pressed={!!dark} aria-label="Dark theme" title={dark ? "Switch to light" : "Switch to dark"}
    onClick={() => apply(!dark)}>{dark ? <Sun size={16} /> : <Moon size={16} />}</button>;
}
