"use client";
import { useState } from "react";
import useSWR from "swr";
import { getAutopilot, setAutopilot } from "@/lib/api";
import { localDate } from "./desk";

/** One line: is it on, what goes out next and when, and the switch. */
export default function AutopilotStrip() {
  const { data, error, mutate } = useSWR("autopilot", getAutopilot, { refreshInterval: 60000 });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  if (!data) return error ? <p role="alert" className="desk-error">Auto-poster status could not be loaded.</p> : null;

  async function flip() {
    setBusy(true); setProblem("");
    try { await mutate(await setAutopilot(!data!.on), { revalidate: false }); }
    catch { setProblem("That did not save. Try again in a few seconds."); }
    finally { setBusy(false); }
  }

  return <section className="rd-auto" aria-label="Auto-poster">
    <div className="rd-autotext">
      <strong>Auto-poster is {data.on ? "on" : "off"}</strong>
      {data.on && data.next && <p>Next on X, {localDate(data.next.at)}: {data.next.text.split("\n")[0]}</p>}
      {data.on && !data.next && !data.alert && <p>Choosing the next post. This can take ten minutes.</p>}
      {data.on && data.next && <p className="rd-small">Veto that draft below to stop it. A different one takes its place.</p>}
      {(problem || data.alert) && <p role="alert" className="rd-warning">{problem || data.alert}</p>}
    </div>
    <button className="desk-button" disabled={busy} onClick={() => void flip()}>{busy ? "Saving…" : data.on ? "Pause" : "Turn on"}</button>
  </section>;
}
