"use client";

import { useState } from "react";
import { CalendarClock, FileText, Film, Image, Send, Video, ArrowRight } from "lucide-react";
import { ProjectSelector } from "@/components/ProjectSelector";
import { PlatformGrid } from "@/components/PlatformGrid";
import { PlatformChipGroup } from "@/components/ui/PlatformChip";
import { SlotPicker } from "@/components/hub";
import { dayTime } from "@/lib/when";
import { generateContent, postNow } from "@/lib/api";
import type { Content, ContentType, Platform } from "@/lib/types";

const types = [
  { key: "text", label: "Text", Icon: FileText }, { key: "image", label: "Image", Icon: Image },
  { key: "video", label: "Video", Icon: Video }, { key: "reel", label: "Reel", Icon: Film },
] as const;

export function QuickPost() {
  const [step, setStep] = useState<"compose" | "preview" | "done" | "planned">("compose");
  const [project, setProject] = useState("dirco");
  const [topic, setTopic] = useState("");
  const [type, setType] = useState<ContentType>("text");
  const [platforms, setPlatforms] = useState<Platform[]>(["twitter"]);
  const [result, setResult] = useState<Content | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [planning, setPlanning] = useState(false);
  const [planned, setPlanned] = useState("");

  async function generate() {
    if (!topic.trim() || !platforms.length || loading) return;
    setLoading(true);
    setError("");
    try {
      const draft = await generateContent({ project_slug: project, content_type: type, topic, platforms, auto_approve: true });
      setResult(draft);
      setStep("preview");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Draft generation failed."); }
    finally { setLoading(false); }
  }
  async function publish() {
    if (!result || loading) return;
    setLoading(true);
    setError("");
    try { await postNow(result.id, platforms); setStep("done"); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "The publisher could not accept the post."); }
    finally { setLoading(false); }
  }
  function reset() {
    setStep("compose");
    setTopic("");
    setResult(null);
    setPlanning(false);
    setError("");
  }
  return (
    <div className="compose-box">
      <div className="compose-head">
        <h2>{step === "preview" ? "Preview draft" : step === "planned" ? "Scheduled" : step === "done" ? "Post queued" : "Compose a draft"}</h2>
        <span className="desk-meta">{step === "compose" ? "01 / 03" : step === "preview" ? "02 / 03" : "03 / 03"}</span>
      </div>
      {step === "compose" && <div className="compose-body">
        <fieldset disabled={loading}><legend>Project</legend><ProjectSelector value={project} onChange={setProject} /></fieldset>
        <fieldset disabled={loading}><legend>Format</legend><div className="desk-chooser">
          {types.map(({ key, label, Icon }) => <button type="button" key={key} aria-pressed={type === key} onClick={() => setType(key)}><Icon size={14} />{label}</button>)}
        </div></fieldset>
        <div><label htmlFor="campaign-brief" className="compose-label">Brief</label>
          <textarea id="campaign-brief" rows={3} value={topic} disabled={loading} placeholder="Describe the story you want to publish…" onChange={event => setTopic(event.target.value)}
            onKeyDown={event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); generate(); } }} />
        </div>
        <fieldset disabled={loading}><legend>Channels</legend><PlatformGrid value={platforms} onChange={setPlatforms} /></fieldset>
        {error && <p className="desk-error" role="alert">{error}</p>}
        <button className="desk-button primary" type="button" onClick={generate} disabled={loading || !topic.trim() || !platforms.length}>{loading ? "Generating draft…" : "Generate draft"}<ArrowRight size={15} /></button>
      </div>}
      {step === "preview" && result && <div className="compose-body">
        {result.title && <strong>{result.title}</strong>}<div className="compose-preview">{result.body}</div>
        <PlatformChipGroup platforms={platforms} />
        {error && <p className="desk-error" role="alert">{error}</p>}
        <div className="record-actions"><button type="button" className="desk-button primary" disabled={loading} onClick={publish}><Send size={14} />{loading ? "Sending…" : "Post now"}</button>
          {!planning && <button type="button" className="desk-button" disabled={loading} onClick={() => setPlanning(true)}><CalendarClock size={14} />Schedule</button>}
          <button type="button" className="desk-button" disabled={loading} onClick={reset}>Discard</button></div>
        {planning && <SlotPicker post={{ id: result.id, kind: "content", platforms, media_url: result.media_url }} onCancel={() => setPlanning(false)} onDone={at => { setPlanned(at); setStep("planned"); }} />}
      </div>}
      {step === "planned" && <div className="compose-body"><p role="status">Goes out {dayTime(planned)}.</p><button type="button" className="desk-button" onClick={reset}>Compose another draft</button></div>}
      {step === "done" && <div className="compose-body"><p role="status">The publisher accepted this post for delivery.</p>
        <PlatformChipGroup platforms={platforms} /><button type="button" className="desk-button" onClick={reset}>Compose another draft</button></div>}
    </div>
  );
}
