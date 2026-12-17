#!/usr/bin/env node
/**
 * Owner alert: one message to Vinta's Telegram and inbox, through the brain's existing senders.
 * stdin {subject, text, html, telegram, channels}  ->  stdout {telegram:{ok,why}, email:{ok,why}}
 * Run it with a bare environment: inherited DirCoMedia tokens would shadow the brain's own.
 */
const path = require("path");
const brain = process.env.VINTINUUM_API_DIR || "/home/vinta/vintinuum-api";

(async () => {
  let raw = "";
  for await (const chunk of process.stdin) raw += chunk;
  const msg = JSON.parse(raw);
  const envFile = path.join(brain, ".env");
  if (typeof process.loadEnvFile === "function") process.loadEnvFile(envFile);
  else {
    const result = require(path.join(brain, "node_modules/dotenv")).config({ path: envFile, quiet: true });
    if (result.error) throw result.error;
  }
  const want = msg.channels || ["telegram", "email"];
  const out = {};
  const log = console.log;
  console.log = console.error; // the senders may chat; stdout carries only the receipt
  if (want.includes("telegram")) {
    try {
      const r = await require(path.join(brain, "trading-council-report")).sendTelegram({ text: msg.telegram });
      out.telegram = { ok: !!r.ok, why: r.ok ? undefined : r.degraded };
    } catch (e) { out.telegram = { ok: false, why: String(e.message || e).slice(0, 120) }; }
  }
  if (want.includes("email")) {
    try {
      const to = process.env.OWNER_EMAIL;
      const r = to ? await require(path.join(brain, "mailer")).sendMail({ to, subject: msg.subject, text: msg.text, html: msg.html })
        : { sent: false, reason: "OWNER_EMAIL is not set" };
      out.email = { ok: !!r.sent, why: r.sent ? undefined : r.reason };
    } catch (e) { out.email = { ok: false, why: String(e.message || e).slice(0, 120) }; }
  }
  log(JSON.stringify(out));
  process.exit(0);
})().catch((e) => { console.error(e.message); process.exit(1); });
