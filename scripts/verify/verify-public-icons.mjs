#!/usr/bin/env node
/**
 * Proves the login still guards everything except the manifest and icon files (MCT57SQ).
 *   node scripts/verify/verify-public-icons.mjs                          starts a throwaway gateway, acts as an internet visitor
 *   node scripts/verify/verify-public-icons.mjs https://dircomedia.com   checks the live site
 */
import http from "node:http";
import https from "node:https";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";

const live = process.argv[2];
const PORT = 46123, UP = 46124;
const throwaway = randomBytes(24).toString("hex"); // this run only
const base = new URL(live || `http://127.0.0.1:${PORT}`);
let gw, stub;
if (!live) {
  // Stands in for Next and the API: a 200 from it means the gate let the request through.
  stub = http.createServer((_, res) => res.end("inside")).listen(UP, "127.0.0.1");
  gw = spawn(process.execPath, [fileURLToPath(new URL("../../gateway.js", import.meta.url))], {
    stdio: ["ignore", "ignore", "inherit"],
    env: { ...process.env, GATEWAY_PORT: PORT, NEXT_PORT: UP, API_PORT: UP, OWNER_API_TOKEN: throwaway,
      DIRCOMEDIA_MASTER_PASSWORD_HASH: throwaway, DIRCOMEDIA_SESSION_SECRET: throwaway, GATEWAY_SHARED_SECRET: throwaway },
  });
}
// Raw request: fetch() would tidy ../ away before it was ever sent.
const ask = (path, method = "GET", extra = {}) => new Promise((ok, bad) => {
  const r = (base.protocol === "https:" ? https : http).request(
    { hostname: base.hostname, port: base.port, path, method, headers: { ...(live ? {} : { "cf-ray": "test", "cf-connecting-ip": "203.0.113.9" }), ...extra } },
    (res) => { const b = []; res.on("data", (d) => b.push(d)); res.on("end", () => ok({ status: res.statusCode, type: res.headers["content-type"] || "", location: res.headers.location || "", body: Buffer.concat(b) })); });
  r.setTimeout(15000, () => r.destroy(new Error(`${method} ${path}: no answer`)));
  r.on("error", bad); r.end();
});
let bad = 0;
const check = (good, line) => { if (!good) bad++; console.log(`${good ? "PASS" : "FAIL"} ${line}`); };

try {
  for (let i = 0; !live && i < 50; i++) { try { await ask("/__gateway/health"); break; } catch { await new Promise((r) => setTimeout(r, 100)); } }
  const m = await ask("/manifest.webmanifest");
  check(m.status === 200 && m.type.startsWith("application/manifest+json"), `/manifest.webmanifest ${m.status} ${m.type}`);
  const icons = m.status === 200 ? JSON.parse(m.body).icons : [];
  check(icons.some((i) => i.purpose === "maskable"), "manifest lists a maskable icon");
  for (const src of [...icons.map((i) => i.src), "/icons/apple-touch-icon.png"]) {
    const r = await ask(src);
    check(r.status === 200 && r.type === "image/png" && r.body.subarray(1, 4).toString() === "PNG", `${src} ${r.status} ${r.type} ${r.body.length}b`);
  }
  const icon = "/icons/dircomedia-192.png";
  for (const [path, method] of [["/"], ["/approvals"], ["/dirco-logo.svg"], ["/icons/"], ["/icons/nope.png"], [icon + "/"], [icon + "/../../approvals"],
    ["/icons/../approvals"], ["/icons/..%2f..%2fbackend/.env"], ["/icons/%2e%2e/%2e%2e/.env"], ["/" + icon], [icon.toUpperCase()], [icon + "%00"], [icon + "?x=/api/"], [icon, "POST"], [icon, "DELETE"], ["/manifest.webmanifest/x"]]) {
    const r = await ask(path, method);
    // Cloudflare may refuse a malformed path itself (400/403); that is still closed.
    const closed = (r.status === 302 && /^(https:\/\/[^/]+)?\/__auth\/login$/.test(r.location)) || (live && [400, 403].includes(r.status));
    check(closed, `closed: ${method || "GET"} ${path} ${r.status}`);
  }
  for (const path of ["/api/", "/api/v1/projects/", "/api/v1/broadcast/pending"]) {
    const r = await ask(path);
    check(r.status === 401, `closed: ${path} ${r.status}`);
  }
  for (const [name, extra] of [["made-up Access header", { "cf-access-jwt-assertion": "x" }], ["malformed cookie", { cookie: "a=%zz" }],
    ["forged session", { cookie: "dcm_session=9999999999999.x.y" }], ["wrong gateway secret", { "x-gateway-secret": "x" }]]) {
    const down = () => ({ status: "gateway died" });
    const page = await ask("/", "GET", extra).catch(down), api = await ask("/api/v1/projects/", "GET", extra).catch(down);
    check(page.status === 302 && api.status === 401, `closed: ${name} -> / ${page.status}, /api/v1/projects/ ${api.status}`);
  }
  check((await ask("/__gateway/health").catch(() => ({}))).status === 200, "gateway still up afterwards");
  if (!live) {
    const { default: auth } = await import("../../auth.js");
    const r = await ask("/", "GET", { cookie: `${auth.COOKIE}=${auth.issueSession(throwaway)}` }).catch(() => ({}));
    check(r.status === 200 && String(r.body) === "inside", `signed-in owner still gets in ${r.status}`);
  }
} finally { gw?.kill(); stub?.close(); }
console.log(bad ? `${bad} FAILED` : "ALL PASS");
process.exit(bad ? 1 : 0);
