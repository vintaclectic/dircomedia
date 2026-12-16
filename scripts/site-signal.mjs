// Reads DirHaven's own visit counts (H9VFES2 site analytics) and prints JSON. Read-only, totals only.
import { createRequire } from 'module';
const D = createRequire('/home/vinta/dirhaven/server/')('better-sqlite3');
const db = new D('/mnt/HC_Volume_107226800/dirhaven-data/dirhaven.db', { readonly: true, timeout: 5000 });
const since = (n) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);
const q = db.prepare('SELECT val, SUM(count) n FROM site_analytics_daily WHERE day >= ? AND dim = ? GROUP BY val');
const map = (dim, days) => Object.fromEntries(q.all(since(days), dim).map(r => [r.val, r.n]));
const pick = (o, f) => Object.fromEntries(Object.entries(o).filter(([k]) => f(k)));
console.log(JSON.stringify({
  updated: new Date().toISOString(), hours: map('hour', 21),
  campaigns: pick(map('utm_campaign', 60), k => k.startsWith('x-')),
  signups_x: map('ref_signup', 60).x || 0, channels: map('channel', 7),
}));
