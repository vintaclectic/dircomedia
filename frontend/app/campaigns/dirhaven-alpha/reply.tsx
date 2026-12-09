"use client";

import { useState } from "react";

export function ReplyDraft({ copy, permalink }: { copy: string; permalink: string }) {
  const [feedback, setFeedback] = useState("");
  return <section className="rd-secondary" aria-labelledby="reply-heading">
    <h2 className="desk-section-title" id="reply-heading">Correction for the original thread</h2>
    <p className="rd-small">Review the wording, then use Reddit’s comment box while signed in as the author. To amend the post itself, use its Edit control.</p>
    <textarea className="rd-selection" aria-label="Correction to copy into Reddit" readOnly rows={5} value={copy}
      onFocus={event => event.currentTarget.select()} />
    <div className="rd-actions"><button className="desk-button" onClick={async () => {
      try { await navigator.clipboard.writeText(copy); setFeedback("Correction copied."); }
      catch { setFeedback("Select the text above and copy it manually."); }
    }}>Copy correction</button>
    <a className="desk-button primary" href={permalink} target="_blank" rel="noreferrer">Reply on the original post ↗</a></div>
    {feedback && <p className="rd-small" role="status">{feedback}</p>}
  </section>;
}
