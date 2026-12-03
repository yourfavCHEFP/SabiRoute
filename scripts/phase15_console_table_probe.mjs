#!/usr/bin/env node
/**
 * Phase 15 console routing-table probe.
 *
 * Serves the shipped static bundle, opens it in headless Chrome, answers the
 * five admin endpoints from in-page fixtures, and asserts the table the
 * browser actually built. Node built-ins only.
 *
 *   node scripts/phase15_console_table_probe.mjs --scenario default
 *   node scripts/phase15_console_table_probe.mjs --scenario empty
 *   node scripts/phase15_console_table_probe.mjs --scenario filter
 *
 * Exit 0 = every check passed, 1 = a check failed, 2 = could not run.
 */
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { readFileSync, existsSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, extname, resolve } from 'node:path';

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const i = argv.indexOf('--' + name);
  return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : dflt;
};

const SCENARIO = arg('scenario', 'default');
const ROOT = resolve(arg('root', join(import.meta.dirname, '..')));
const WEB = join(ROOT, 'web', 'dashboard');
const CHROME = process.env.PHASE15_CHROME ||
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class CDP {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.pending = new Map(); this.handlers = new Map();
    ws.addEventListener('message', (ev) => {
      let msg; try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg.id !== undefined) {
        const p = this.pending.get(msg.id);
        if (p) { this.pending.delete(msg.id); msg.error ? p.reject(new Error(JSON.stringify(msg.error))) : p.resolve(msg.result); }
      } else {
        for (const h of this.handlers.get(msg.method) || []) h(msg.params);
      }
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      setTimeout(() => { if (this.pending.delete(id)) reject(new Error('timeout ' + method)); }, 30000);
    });
  }
  on(method, fn) {
    if (!this.handlers.has(method)) this.handlers.set(method, []);
    this.handlers.get(method).push(fn);
  }
  once(method, ms = 30000) {
    return new Promise((resolve, reject) => {
      const t = setTimeout(() => reject(new Error('timeout event ' + method)), ms);
      this.on(method, (p) => { clearTimeout(t); resolve(p); });
    });
  }
}

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8' };

function serve() {
  return new Promise((resolve) => {
    const server = createServer((req, res) => {
      const path = req.url.split('?')[0];
      const file = path === '/' || path === '' ? 'index.html' : path.replace(/^\//, '');
      const full = join(WEB, file);
      if (!full.startsWith(WEB) || !existsSync(full)) { res.writeHead(404); res.end('not found'); return; }
      res.writeHead(200, { 'Content-Type': MIME[extname(full)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
      res.end(readFileSync(full));
    });
    server.listen(0, '127.0.0.1', () => resolve(server));
  });
}

function fixtures() {
  const soon = new Date(Date.now() + 120000).toISOString();
  const base = {
    '/admin/health': {
      'alpha/up': { healthy: true, observed: true, ok: 10, fail: 0, rel: 0 },
      'beta/down': { healthy: false, observed: true, ok: 2, fail: 5, rel: 1 },
      'gamma/held': { healthy: false, observed: true, cooldown_until: soon, ok: 4, fail: 2, rel: 0 },
      'delta/cold': { healthy: null, observed: false },
    },
    '/admin/latency': {
      'alpha/up': { average_ms: 123.44, last_ms: 200.1 },
      'beta/down': { average_ms: 50 },
    },
    '/admin/metrics': { requests_total: 21, requests_successful: 16, requests_failed: 5, requests_rate_limited: 1 },
    '/admin/errors': { rate_limit: { count: 1 } },
    '/admin/usage': { 'alpha/up': { prompt: 10, completion: 20, total: 30 } },
    '/admin/requests/recent': [],
  };
  if (SCENARIO === 'empty') {
    return {
      '/admin/health': {}, '/admin/latency': {}, '/admin/metrics': {},
      '/admin/errors': {}, '/admin/usage': {}, '/admin/requests/recent': [],
    };
  }
  return base;
}

const FILTER_TERM = SCENARIO === 'filter' ? 'beta' : '';

async function waitPort(profile, ms = 25000) {
  const file = join(profile, 'DevToolsActivePort');
  const start = Date.now();
  while (Date.now() - start < ms) {
    if (existsSync(file)) {
      const p = parseInt(readFileSync(file, 'utf8').split('\n')[0], 10);
      if (p > 0) return p;
    }
    await sleep(120);
  }
  throw new Error('DevToolsActivePort never appeared');
}

/** Runs inside the page and returns the rendered table as data. */
const EXTRACT = `(() => {
  const out = { rows: [], headers: [], empty: null, count: 0 };
  const stage = document.getElementById('stage');
  if (!stage) return out;
  const panels = stage.querySelectorAll('section.panel');
  let panel = null;
  for (const p of panels) {
    const t = p.querySelector('.panel-title');
    if (t && /^Deployments$/i.test(t.textContent.trim())) { panel = p; break; }
  }
  if (!panel) return out;
  const table = panel.querySelector('table.data');
  if (!table) {
    const e = panel.querySelector('.empty');
    out.empty = e ? e.textContent.replace(/\\s+/g, ' ').trim() : null;
    return out;
  }
  out.headers = Array.from(table.querySelectorAll('thead th')).map(th => th.textContent.trim());
  const body = table.querySelector('tbody');
  out.count = body ? body.querySelectorAll('tr').length : 0;
  for (const tr of (body ? body.querySelectorAll('tr') : [])) {
    const tds = tr.querySelectorAll('td');
    const state = tds[1] && tds[1].querySelector('.badge');
    out.rows.push({
      route: tds[0] ? tds[0].textContent.trim() : null,
      state: state ? state.textContent.replace(/\\s+/g, ' ').trim() : null,
      stateClass: state ? state.className : null,
      cells: Array.from(tds).map(td => td.textContent.trim()),
    });
  }
  return out;
})()`;

async function main() {
  if (!existsSync(CHROME)) { console.error('SKIP: chrome not found at ' + CHROME); return 2; }
  const server = await serve();
  const port = server.address().port;
  const profile = mkdtempSync(join(tmpdir(), 'p15probe-'));
  const chrome = spawn(CHROME, [
    '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile,
    '--no-first-run', '--no-default-browser-check', '--disable-extensions',
    '--disable-background-networking', '--hide-scrollbars', '--window-size=1440,1000',
    'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });

  try {
    const dport = await waitPort(profile);
    let target = null;
    const deadline = Date.now() + 15000;
    while (Date.now() < deadline && !target) {
      const list = await (await fetch(`http://127.0.0.1:${dport}/json/list`)).json();
      target = list.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
      if (!target) await sleep(150);
    }
    if (!target) throw new Error('no page target');

    const ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((res, rej) => {
      ws.addEventListener('open', res, { once: true });
      ws.addEventListener('error', () => rej(new Error('ws error')), { once: true });
    });
    const cdp = new CDP(ws);
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');

    const FIX = JSON.stringify(fixtures());
    const stub = `(() => {
      const FIX = ${FIX};
      const NOW = new Date().toISOString();
      window.fetch = async (url) => {
        const path = new URL(String(url), location.href).pathname;
        const body = FIX[path] === undefined ? {} : FIX[path];
        return new Response(JSON.stringify(body), {
          status: 200,
          headers: { 'Content-Type': 'application/json', 'X-Snapshot-At': NOW, 'X-Snapshot-Max-Age': '120' },
        });
      };
    })();`;
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', { source: stub });

    const loaded = cdp.once('Page.loadEventFired');
    await cdp.send('Page.navigate', { url: `http://127.0.0.1:${port}/#routing` });
    await loaded;

    let ready = false;
    const rDeadline = Date.now() + 15000;
    while (Date.now() < rDeadline) {
      const r = await cdp.send('Runtime.evaluate', {
        expression: `(() => { const s=document.getElementById('stage'); return s ? s.querySelectorAll('table.data tbody tr, .empty').length : 0; })()`,
        returnByValue: true,
      });
      if ((r.result && r.result.value) > 0) { ready = true; break; }
      await sleep(150);
    }
    if (!ready) throw new Error('the table never rendered');

    if (FILTER_TERM) {
      await cdp.send('Runtime.evaluate', {
        expression: `(() => {
          const input = document.getElementById('rail-search');
          if (!input) return 'no-input';
          input.value = ${JSON.stringify(FILTER_TERM)};
          input.dispatchEvent(new Event('input', { bubbles: true }));
          return 'typed';
        })()`,
        returnByValue: true,
      });
      await sleep(400);
    }

    const res = await cdp.send('Runtime.evaluate', { expression: EXTRACT, returnByValue: true });
    const data = res.result.value;

    // ---- assertions -------------------------------------------------------
    const checks = [];
    const check = (id, ok, detail) => checks.push({ id, ok: !!ok, detail });
    const emDash = '—';
    const rows = data.rows;
    const byRoute = Object.fromEntries(rows.map(r => [r.route, r]));

    if (SCENARIO === 'empty') {
      check('empty-state', data.empty && /No deployments reporting/.test(data.empty),
        'empty text: ' + JSON.stringify(data.empty));
      check('empty-no-table', rows.length === 0, 'rows: ' + rows.length);
    } else if (SCENARIO === 'filter') {
      check('filter-narrows', rows.length === 1 && rows[0].route === 'beta/down',
        'rows: ' + rows.map(r => r.route).join(','));
    } else {
      check('column-order', JSON.stringify(data.headers) === JSON.stringify(
        ['Route', 'State', 'OK', 'Fail', 'Rel', 'Avg', 'Last', 'Hold']),
        'headers: ' + JSON.stringify(data.headers));
      check('one-row-per-deployment', rows.length === 4, 'rows: ' + rows.length);
      check('state-up', byRoute['alpha/up'] && byRoute['alpha/up'].state === 'up',
        'alpha state: ' + (byRoute['alpha/up'] || {}).state);
      check('state-down', byRoute['beta/down'] && byRoute['beta/down'].state === 'down',
        'beta state: ' + (byRoute['beta/down'] || {}).state);
      check('cooldown-beats-unavailable',
        byRoute['gamma/held'] && byRoute['gamma/held'].state === 'held',
        'gamma state: ' + (byRoute['gamma/held'] || {}).state);
      check('unobserved-is-unknown',
        byRoute['delta/cold'] && byRoute['delta/cold'].state === 'unknown',
        'delta state: ' + (byRoute['delta/cold'] || {}).state);
      check('latency-joined',
        byRoute['alpha/up'] && byRoute['alpha/up'].cells[5] === '123.4',
        'alpha avg: ' + (byRoute['alpha/up'] || {}).cells?.[5]);
      check('latency-joined-second',
        byRoute['beta/down'] && byRoute['beta/down'].cells[5] === '50',
        'beta avg: ' + (byRoute['beta/down'] || {}).cells?.[5]);
      check('unknown-is-em-dash-not-zero',
        byRoute['delta/cold'] && [2, 3, 4, 5, 6, 7].every(i => byRoute['delta/cold'].cells[i] === emDash),
        'delta cells: ' + JSON.stringify((byRoute['delta/cold'] || {}).cells));
      check('severity-order',
        rows.map(r => r.route).join(',') === 'beta/down,gamma/held,delta/cold,alpha/up',
        'order: ' + rows.map(r => r.route).join(','));
      const hold = byRoute['gamma/held'] ? parseInt(byRoute['gamma/held'].cells[7], 10) : NaN;
      check('hold-seconds', hold > 100 && hold <= 120, 'hold: ' + hold);
      check('up-counters', byRoute['alpha/up'] && byRoute['alpha/up'].cells[2] === '10'
        && byRoute['alpha/up'].cells[3] === '0' && byRoute['alpha/up'].cells[4] === '0',
        'alpha cells: ' + JSON.stringify((byRoute['alpha/up'] || {}).cells));
    }

    const failed = checks.filter(c => !c.ok);
    console.log(JSON.stringify({ scenario: SCENARIO, rows, checks }, null, 2));
    if (failed.length) { console.error('FAILED: ' + failed.map(c => c.id).join(', ')); return 1; }
    console.error(`PASS: ${checks.length}/${checks.length} checks (${SCENARIO})`);
    return 0;
  } finally {
    chrome.kill('SIGTERM');
    server.close();
  }
}

main().then((c) => process.exit(c)).catch((e) => { console.error('ERROR: ' + e.message); process.exit(2); });
