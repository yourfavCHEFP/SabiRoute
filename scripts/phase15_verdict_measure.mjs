#!/usr/bin/env node
// Measure the console verdict at 1024px: does the display-size sentence wrap
// or overflow the content column? Node built-ins only.
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { readFileSync, existsSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, extname, resolve } from 'node:path';

const ROOT = resolve(import.meta.dirname, '..');
const WEB = join(ROOT, 'web', 'dashboard');
const CHROME = process.env.PHASE15_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const WIDTH = parseInt(process.env.PHASE15_WIDTH || '1024', 10);
const OUT = process.env.PHASE15_OUT || '/tmp/p15-verdict.json';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8' };

class CDP {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.pending = new Map(); this.handlers = new Map();
    ws.addEventListener('message', (ev) => {
      let m; try { m = JSON.parse(ev.data); } catch { return; }
      if (m.id !== undefined) { const p = this.pending.get(m.id); if (p) { this.pending.delete(m.id); m.error ? p.reject(new Error(JSON.stringify(m.error))) : p.resolve(m.result); } }
      else for (const h of this.handlers.get(m.method) || []) h(m.params);
    });
  }
  send(method, params = {}) {
    const id = ++this.id; this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((res, rej) => { this.pending.set(id, { resolve: res, reject: rej }); setTimeout(() => { if (this.pending.delete(id)) rej(new Error('timeout ' + method)); }, 30000); });
  }
  on(m, f) { if (!this.handlers.has(m)) this.handlers.set(m, []); this.handlers.get(m).push(f); }
  once(m, ms = 30000) { return new Promise((res, rej) => { const t = setTimeout(() => rej(new Error('timeout ' + m)), ms); this.on(m, (p) => { clearTimeout(t); res(p); }); }); }
}

function fixtures() {
  const soon = new Date(Date.now() + 120000).toISOString();
  return {
    '/admin/health': {
      'alpha/up': { healthy: true, observed: true, ok: 10, fail: 0, rel: 0 },
      'beta/down': { healthy: false, observed: true, ok: 2, fail: 5, rel: 1 },
      'gamma/held': { healthy: false, observed: true, cooldown_until: soon, ok: 4, fail: 2, rel: 0 },
      'delta/cold': { healthy: null, observed: false },
    },
    '/admin/latency': { 'alpha/up': { average_ms: 123.44, last_ms: 200.1 }, 'beta/down': { average_ms: 50 } },
    '/admin/metrics': { requests_total: 21, requests_successful: 16, requests_failed: 5, requests_rate_limited: 1 },
    '/admin/errors': { rate_limit: { count: 1 } },
    '/admin/usage': { 'alpha/up': { prompt: 10, completion: 20, total: 30 } },
    '/admin/requests/recent': [],
  };
}

async function main() {
  if (!existsSync(CHROME)) { console.log('SKIP chrome'); return 2; }
  const server = createServer((req, res) => {
    const p = req.url.split('?')[0];
    const f = p === '/' ? 'index.html' : p.replace(/^\//, '');
    const full = join(WEB, f);
    if (!full.startsWith(WEB) || !existsSync(full)) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { 'Content-Type': MIME[extname(full)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
    res.end(readFileSync(full));
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const port = server.address().port;
  const profile = mkdtempSync(join(tmpdir(), 'p15verdict-'));
  const chrome = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile,
    '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--hide-scrollbars',
    `--window-size=${WIDTH},900`, 'about:blank'], { stdio: ['ignore', 'ignore', 'ignore'] });
  try {
    const dp = join(profile, 'DevToolsActivePort');
    let dport = 0;
    for (let i = 0; i < 200 && !dport; i++) { if (existsSync(dp)) { const p = parseInt(readFileSync(dp, 'utf8').split('\n')[0], 10); if (p > 0) dport = p; } if (!dport) await sleep(100); }
    if (!dport) throw new Error('no devtools port');
    let target = null;
    for (let i = 0; i < 100 && !target; i++) { const l = await (await fetch(`http://127.0.0.1:${dport}/json/list`)).json(); target = l.find(t => t.type === 'page'); if (!target) await sleep(100); }
    const ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((res, rej) => { ws.addEventListener('open', res, { once: true }); ws.addEventListener('error', rej, { once: true }); });
    const cdp = new CDP(ws);
    await cdp.send('Page.enable'); await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: WIDTH, height: 900, deviceScaleFactor: 1, mobile: false });
    const FIX = JSON.stringify(fixtures());
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', { source: `(() => { const F=${FIX}; const N=new Date().toISOString(); window.fetch = async (u) => { const p = new URL(String(u), location.href).pathname; return new Response(JSON.stringify(F[p] === undefined ? {} : F[p]), { status: 200, headers: { 'Content-Type': 'application/json', 'X-Snapshot-At': N, 'X-Snapshot-Max-Age': '120' } }); }; })();` });
    const loaded = cdp.once('Page.loadEventFired');
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/#routing` });
    await loaded;
    await sleep(1800);
    const r = await cdp.send('Runtime.evaluate', { returnByValue: true, expression: `(() => {
      const all = Array.from(document.querySelectorAll('[class]'));
      const cands = all.filter(e => /verdict/i.test(e.className) && (e.textContent || '').trim().length > 30)
        .map(e => { const c = getComputedStyle(e); return { el: e, font: parseFloat(c.fontSize) || 0 }; })
        .sort((a, b) => b.font - a.font);
      const el = cands.length ? cands[0].el : null;
      if (!el) return { found: false, classes: all.slice(0, 40).map(e => String(e.className)).filter(Boolean) };
      const cs = getComputedStyle(el); const b = el.getBoundingClientRect();
      const lh = parseFloat(cs.lineHeight) || 0;
      const content = el.closest('main, section, .content, .col') || el.parentElement;
      const cb = content.getBoundingClientRect();
      return { found: true, cls: el.className, text: (el.textContent||'').trim().slice(0,80),
        w: Math.round(b.width), h: Math.round(b.height), font: cs.fontSize, lineHeight: lh,
        lines: lh ? Math.round(b.height / lh) : null,
        contentWidth: Math.round(cb.width), overflowX: el.scrollWidth > el.clientWidth + 1,
        overflowY: el.scrollHeight > el.clientHeight + 1 };
    })()` });
    const v = r.result.value;
    writeFileSync(OUT, JSON.stringify(v, null, 2));
    if (!v.found) { console.log('NO VERDICT ELEMENT'); return 1; }
    console.log(`lines=${v.lines} h=${v.h} w=${v.w} font=${v.font} col=${v.contentWidth} ox=${v.overflowX ? 1 : 0}`);
    return v.overflowX ? 1 : 0;
  } finally { chrome.kill('SIGTERM'); server.close(); }
}
main().then((c) => process.exit(c)).catch((e) => { console.log('ERR ' + e.message.slice(0, 50)); process.exit(2); });
