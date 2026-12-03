#!/usr/bin/env node
/**
 * Dumps the accessibility surface of the shipped console for the screen-reader
 * sheet. Read-only: serves web/dashboard, stubs the admin endpoints, prints
 * JSON. It writes no files.
 *
 *   node scripts/phase15_sr_surface.mjs
 *
 * Used once by hand to build SCREEN-READER-SHEET-2026-12-04.md. Not part of CI.
 */
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { readFileSync, existsSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, extname, resolve } from 'node:path';

const ROOT = resolve(import.meta.dirname, '..');
const WEB = join(ROOT, 'web', 'dashboard');
const CHROME = process.env.PHASE15_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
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
  send(method, params = {}, sessionId) {
    const id = ++this.id; this.ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    return new Promise((res, rej) => { this.pending.set(id, { resolve: res, reject: rej }); setTimeout(() => { if (this.pending.delete(id)) rej(new Error('timeout ' + method)); }, 30000); });
  }
  on(m, f) { if (!this.handlers.has(m)) this.handlers.set(m, []); this.handlers.get(m).push(f); }
  once(m, ms = 30000) { return new Promise((res, rej) => { const t = setTimeout(() => rej(new Error('timeout ' + m)), ms); this.on(m, (p) => { clearTimeout(t); res(p); }); }); }
}

const soon = new Date(Date.now() + 120000).toISOString();
const DATA = {
  '/admin/health': {
    'alpha/up': { healthy: true, observed: true, ok: 10, fail: 0, rel: 0 },
    'beta/down': { healthy: false, observed: true, ok: 2, fail: 5, rel: 1 },
    'gamma/held': { healthy: false, observed: true, cooldown_until: soon, ok: 4, fail: 2, rel: 0 },
  },
  '/admin/latency': { 'alpha/up': { average_ms: 123.44, last_ms: 200.1 } },
  '/admin/metrics': { requests_total: 21, requests_successful: 16, requests_failed: 5, requests_rate_limited: 1 },
  '/admin/errors': {}, '/admin/usage': {}, '/admin/requests/recent': [],
};

function serve() {
  return new Promise((res) => {
    const srv = createServer((req, res2) => {
      const p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
      const f = join(WEB, p === '/' ? 'index.html' : p.replace(/^\//, ''));
      if (!f.startsWith(WEB) || !existsSync(f) || !MIME[extname(f)]) { res2.writeHead(404); res2.end('no'); return; }
      res2.writeHead(200, { 'Content-Type': MIME[extname(f)] }); res2.end(readFileSync(f));
    });
    srv.listen(0, '127.0.0.1', () => res({ srv, port: srv.address().port }));
  });
}

const WALK = `(() => {
  const name = (el) => (el.getAttribute('aria-label') || el.getAttribute('title') || (el.textContent || '')).trim().replace(/\\s+/g, ' ').slice(0, 60);
  const landmarks = [...document.querySelectorAll('header, nav, main, aside, footer, section, [role]')]
    .filter((el) => el.getAttribute('role') || ['HEADER','NAV','MAIN','ASIDE','FOOTER','SECTION'].includes(el.tagName))
    .map((el) => ({ tag: el.tagName.toLowerCase(), role: el.getAttribute('role') || '', label: name(el) }))
    .filter((n) => n.label || n.role);
  const controls = [...document.querySelectorAll('button, [role=button], input, select, a[href], [tabindex]')]
    .map((el) => ({ tag: el.tagName.toLowerCase(), type: el.type || '', label: name(el), pressed: el.getAttribute('aria-pressed') }))
    .slice(0, 24);
  const ths = [...document.querySelectorAll('th')].map((el) => name(el)).slice(0, 12);
  const verdict = document.querySelector('[class*=verdict]');
  return {
    title: document.title,
    headings: [...document.querySelectorAll('h1,h2,h3')].map(name).slice(0, 12),
    landmarks: landmarks.slice(0, 16),
    controls,
    tableHeaders: ths,
    bodyRows: document.querySelectorAll('tbody tr').length,
    pressedToggles: document.querySelectorAll('[aria-pressed=true]').length,
    verdict: verdict ? name(verdict) : null,
    hasStaleWord: /stale/i.test(document.body.innerText),
  };
})()`;

async function main() {
  if (!existsSync(CHROME)) { console.log(JSON.stringify({ error: 'no chrome' })); process.exit(2); }
  const { srv, port } = await serve();
  const profile = mkdtempSync(join(tmpdir(), 'sr-'));
  const proc = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', '--disable-gpu', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
  const wsUrl = await new Promise((res, rej) => {
    const t = setTimeout(() => rej(new Error('chrome start timeout')), 20000);
    proc.stderr.on('data', (d) => { const m = String(d).match(/ws:\/\/[^\s]+/); if (m) { clearTimeout(t); res(m[0]); } });
  });
  const ws = new WebSocket(wsUrl);
  await new Promise((r) => ws.addEventListener('open', r, { once: true }));
  const cdp = new CDP(ws);
  const { targetInfos } = await cdp.send('Target.getTargets');
  const page = targetInfos.find((t) => t.type === 'page');
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId: page.targetId, flatten: true });
  const send = (m, p = {}) => cdp.send(m, p, sessionId);
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Page.addScriptToEvaluateOnNewDocument', {
    source: `window.fetch = async (url) => { const p = new URL(String(url), location.href).pathname; const d = ${JSON.stringify(DATA)}[p]; return { ok: true, status: 200, headers: { get: () => null }, json: async () => (d === undefined ? {} : d) }; };`,
  });
  await send('Page.navigate', { url: `http://127.0.0.1:${port}/#routing` });
  await sleep(2500);
  const r = await send('Runtime.evaluate', { expression: WALK, returnByValue: true, awaitPromise: false });
  console.log(JSON.stringify(r.result.value, null, 1));
  ws.close(); srv.close(); proc.kill('SIGKILL');
  process.exit(0);
}
main().catch((e) => { console.log(JSON.stringify({ error: String(e.message || e) })); process.exit(1); });
