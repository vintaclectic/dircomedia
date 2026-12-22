/**
 * The DirCoMedia login page — served inline by gateway.js.
 *
 * SELF-CONTAINED BY REQUIREMENT: no external CSS, no CDN font, no bundler. This
 * page is the first thing an unauthenticated visitor touches, so it must not
 * fetch anything from a third party (a compromised CDN would be scripting the
 * one form that guards Vinta's social accounts) and it must render even when
 * Next.js is down.
 *
 * Keep the form self-contained and reserve space for authentication errors.
 */
function loginPage({ error = "", locked = false, retryAfter = 0 } = {}) {
  const msg = locked
    ? `Too many attempts. Try again in ${Math.ceil(retryAfter / 60)} min.`
    : error;
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  return `<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow">
<title>Owner sign in · Dirco Media</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icons/dircomedia-192.png" sizes="192x192" type="image/png">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png" sizes="180x180">
<style>
  :root{color-scheme:light;--paper:#f5f3ed;--sheet:#fffdf7;--ink:#26251f;--muted:#65645c;--rule:#c8c4b7;--accent:#a32d17}
  *{box-sizing:border-box}
  html,body{margin:0}
  body{background:var(--paper);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
  main{display:grid;grid-template-rows:auto 1fr auto;min-height:100svh;max-width:1400px;margin:auto;padding:clamp(20px,4vw,64px)}
  header,footer{display:flex;align-items:center;justify-content:space-between;gap:16px;border-color:var(--rule);font-size:.83rem;color:var(--muted)}
  header{border-bottom:1px solid var(--ink);padding-bottom:16px}
  .wordmark{font-weight:750;letter-spacing:-.06em;color:var(--ink);font-size:1.24rem}
  .wordmark i{color:var(--accent);font-family:Georgia,serif}
  section{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(280px,.85fr);align-items:center;gap:clamp(28px,5vw,88px);padding:clamp(40px,9vh,110px) 0}
  .masthead{align-self:stretch;display:flex;flex-direction:column;justify-content:center;border-right:1px solid var(--rule);padding-right:24px}
  .masthead strong{font:normal clamp(4.5rem,10.8vw,10.5rem)/.80 Georgia,serif;letter-spacing:-.085em}
  .masthead em{font-weight:400;color:var(--accent)}
  .folios{display:flex;align-items:flex-end;gap:5px;height:26px;margin-top:34px}
  .folios b{display:block;width:9px;background:var(--ink);height:13px}.folios b:nth-child(2){height:20px}.folios b:last-child{height:26px;background:var(--accent)}
  .signin{max-width:390px;width:100%;margin:0 auto}
  h1{font:normal clamp(2.15rem,4vw,3.25rem)/1.08 Georgia,serif;letter-spacing:-.045em;margin:0 0 12px}
  p{margin:0}.sub{color:var(--muted);margin-bottom:28px;max-width:36ch}
  label{display:block;font-weight:650;font-size:.86rem;margin-bottom:6px}
  input,button{font:inherit;width:100%;border-radius:4px;min-height:48px}
  input{background:var(--sheet);color:var(--ink);border:1px solid #959286;padding:10px 12px}
  input:focus-visible,button:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
  button{border:0;padding:10px 16px;background:var(--accent);color:white;text-align:left;font-weight:650;cursor:pointer;display:flex;align-items:center;justify-content:space-between}
  button:hover{background:#812412}button:disabled{background:#716c63;cursor:default}
  .err{color:var(--accent);font-size:.85rem;min-height:1.45rem;margin:4px 0}
  footer{border-top:1px solid var(--rule);padding-top:14px}
  @media(max-width:700px){section{grid-template-columns:1fr;gap:32px;align-content:center}.masthead{border-right:0}.masthead strong{font-size:clamp(3.5rem,13vw,5.5rem)}.masthead br{display:none}.folios{display:none}.signin{margin:0;max-width:none}.sub{margin-bottom:20px}}
</style>
</head><body>
  <main>
    <header><span class="wordmark">Dirco<i>.</i></span><span>Private workspace</span></header>
    <section>
      <div class="masthead" aria-hidden="true"><strong>Dirco<br> <em>Media</em></strong><div class="folios"><b></b><b></b><b></b></div></div>
      <div class="signin"><h1>Owner sign in</h1>
        <p class="sub">Unlock the publishing desk to review campaigns and manage connected accounts.</p>
        <form method="POST" action="/__auth/login">
          <label for="pw">Master password</label>
          <input id="pw" name="password" type="password" autocomplete="current-password" aria-describedby="login-error" autofocus required ${locked ? "disabled" : ""} spellcheck="false">
          <p class="err" id="login-error" role="status">${esc(msg)}</p>
          <button type="submit" ${locked ? "disabled" : ""}>Unlock workspace <span aria-hidden="true">→</span></button>
        </form>
      </div>
    </section>
    <footer><span>Dirco Media</span><span>Owner access only</span></footer>
  </main>
</body></html>`;
}
module.exports = { loginPage };
