#!/usr/bin/env node
/**
 * Phase 15 accessibility state coverage.
 *
 * Covers the four states PHASE-15-A11Y-TREE-2026-12-03.md listed as
 * unexercised: the empty ledger, a single failing provider, the narrow spine
 * at 900px, and aria-pressed selection across a deep link / hash restore.
 *
 * Serves the shipped bundle, stubs the admin endpoints per scenario, and reads
 * the real accessibility tree. Node built-ins only.
 *
 *   node scripts/phase15_a11y_states_verify.mjs
 *
 * Exit 0 = all states pass, 1 = a state failed, 2 = could not run.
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
  send(method, params = {}) {
    const id = ++this.id; this.ws.send(JSON.stringify({ id, method, params }));
    return new Promise((res, rej) => { this.pending.set(id, { resolve: res, reject: rej }); setTimeout(() => { if (this.pending.delete(id)) rej(new Error('timeout ' + method)); }, 30000); });
  }
  on(m, f) { if (!this.handlers.has(m)) this.handlers.set(m, []); this.handlers.get(m).push(f); }
  once(m, ms = 30000) { return new Promise((res, rej) => { const t = setTimeout(() => rej(new Error('timeout ' + m)), ms); this.on(m, (p) => { clearTimeout(t); res(p); }); }); }
}

const soon = new Date(Date.now() + 120000).toISOString();
const SETS = {
  default: {
    '/admin/health': {
      'alpha/up': { healthy: true, observed: true, ok: 10, fail: 0, rel: 0 },
      'beta/down': { healthy: false, observed: true, ok: 2, fail: 5, rel: 1 },
      'gamma/held': { healthy: false, observed: true, cooldown_until: soon, ok: 4, fail: 2, rel: 0 },
    },
    '/admin/latency': { 'alpha/up': { average_ms: 123.44, last_ms: 200.1 } },
    '/admin/metrics': { requests_total: 21, requests_successful: 16, requests_failed: 5, requests_rate_limited: 1 },
    '/admin/errors': {}, '/admin/usage': {}, '/admin/requests/recent': [],
  },
  failing: {
    '/admin/health': { 'beta/down': { healthy: false, observed: true, ok: 0, fail: 9, rel: 0 } },
    '/admin/latency': {}, '/admin/metrics': {}, '/admin/errors': {}, '/admin/usage': {}, '/admin/requests/recent': [],
  },
  empty: {
    '/admin/health': {}, '/admin/latency': {}, '/admin/metrics': {},
    '/admin/errors': {}, '/admin/usage': {}, '/admin/requests/recent': [],
  },
};

function serve() {
  return new Promise((resolve) => {
    const s = createServer((req, res) => {
      const p = req.url.split('?')[0];
      const f = p === '/' || p === '' ? 'index.html' : p.replace(/^\//, '');
      const full = join(WEB, f);
      if (!full.startsWith(WEB) || !existsSync(full)) { res.writeHead(404); res.end(); return; }
      res.writeHead(200, { 'Content-Type': MIME[extname(full)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
      res.end(readFileSync(full));
    });
    s.listen(0, '127.0.0.1', () => resolve(s));
  });
}

const STUB = `(() => {
  const SETS = ${JSON.stringify(SETS)};
  const NOW = new Date().toISOString();
  window.fetch = async (url) => {
    const p = new URL(String(url), location.href).pathname;
    const scen = new URL(location.href).searchParams.get('scenario') || 'default';
    const table = SETS[scen] || SETS.default;
    return new Response(JSON.stringify(table[p] === undefined ? {} : table[p]), {
      status: 200, headers: { 'Content-Type': 'application/json', 'X-Snapshot-At': NOW, 'X-Snapshot-Max-Age': '120' },
    });
  };
})();`;

async function main() {
  if (!existsSync(CHROME)) { console.log('SKIP chrome'); return 2; }
  const server = await serve();
  const port = server.address().port;
  const profile = mkdtempSync(join(tmpdir(), 'p15a11y-'));
  const chrome = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile,
    '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--hide-scrollbars',
    '--window-size=1440,1000', 'about:blank'], { stdio: ['ignore', 'ignore', 'ignore'] });
  const results = [];
  const record = (id, ok, detail) => results.push({ id, ok: !!ok, detail });

  try {
    const dp = join(profile, 'DevToolsActivePort');
    let dport = 0;
    for (let i = 0; i < 250 && !dport; i++) { if (existsSync(dp)) { const p = parseInt(readFileSync(dp, 'utf8').split('\n')[0], 10); if (p > 0) dport = p; } if (!dport) await sleep(100); }
    if (!dport) throw new Error('no devtools port');
    let target = null;
    for (let i = 0; i < 120 && !target; i++) { const l = await (await fetch(`http://127.0.0.1:${dport}/json/list`)).json(); target = l.find(t => t.type === 'page'); if (!target) await sleep(100); }
    const ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((res, rej) => { ws.addEventListener('open', res, { once: true }); ws.addEventListener('error', rej, { once: true }); });
    const cdp = new CDP(ws);
    await cdp.send('Page.enable'); await cdp.send('Runtime.enable'); await cdp.send('Accessibility.enable');
    await cdp.send('Page.addScriptToEvaluateOnNewDocument', { source: STUB });

    const evalv = async (expression) => (await cdp.send('Runtime.evaluate', { expression, returnByValue: true })).result.value;
    const goto = async (url) => { const l = cdp.once('Page.loadEventFired'); await cdp.send('Page.navigate', { url }); await l; await sleep(1600); };
    const axNames = async () => {
      const { nodes } = await cdp.send('Accessibility.getFullAXTree');
      return nodes.map(n => (n.name && n.name.value) || '').filter(Boolean);
    };

    // --- 1. empty ledger ---------------------------------------------------
    await goto(`http://127.0.0.1:${port}/?scenario=empty#routing`);
    const emptyRows = await evalv(`document.querySelectorAll('table.data tbody tr').length`);
    const names = await axNames();
    record('empty-ledger-announced',
      emptyRows === 0 && names.some(n => /No deployments reporting/i.test(n)),
      `rows=${emptyRows} named=${names.some(n => /No deployments reporting/i.test(n))}`);

    // --- 2. single failing provider ---------------------------------------
    await goto(`http://127.0.0.1:${port}/?scenario=failing#routing`);
    // Read the CELLS, not the row's concatenated textContent. The old form was
    // `/down/i.test(failRow)`, which matched any row whose text merely
    // CONTAINED "down" — a route called beta/shutdown passed a check about the
    // down state without rendering it (a11y-test-attack §5). A word-boundary
    // repair is not enough either: textContent concatenates cells with no
    // separator, so the real row reads "beta/downdown090———" and \bdown\b
    // finds no trailing boundary. Comparing whole cell values is exact.
    const failRow = await evalv(`(() => {
      const tr = document.querySelector('table.data tbody tr');
      if (!tr) { return null; }
      return Array.from(tr.querySelectorAll('td'))
        .map(c => c.textContent.replace(/\\s+/g, ' ').trim());
    })()`);
    const failNames = await axNames();
    record('single-failure-rendered',
      !!failRow && failRow.indexOf('beta/down') >= 0 && failRow.some(c => /^down$/i.test(c)),
      'cells=' + JSON.stringify(failRow).slice(0, 90));
    record('single-failure-in-ax-tree',
      failNames.some(n => /beta\/down/i.test(n)) && failNames.some(n => /^down$/i.test(n.trim())),
      'named=' + failNames.filter(n => /beta\/down|^down$/i.test(n)).length);

    // --- 3. narrow spine at 900px -----------------------------------------
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 900, height: 900, deviceScaleFactor: 1, mobile: false });
    await goto(`http://127.0.0.1:${port}/?scenario=default`);
    const spine = await evalv(`(() => {
      const rows = Array.from(document.querySelectorAll('.spine-row, .spine [role="button"], .spine button'));
      const named = rows.filter(r => (r.getAttribute('aria-label') || r.textContent || '').trim().length > 0).length;
      return { count: rows.length, named, docW: document.documentElement.scrollWidth, winW: innerWidth };
    })()`);
    record('narrow-spine-present', spine.count > 0, 'rows=' + spine.count);
    record('narrow-spine-named', spine.named === spine.count && spine.count > 0, `named=${spine.named}/${spine.count}`);
    record('narrow-no-page-overflow', spine.docW <= spine.winW + 1, `doc=${spine.docW} win=${spine.winW}`);

    // --- 4. aria-pressed across deep link / hash restore -------------------
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
    await goto(`http://127.0.0.1:${port}/?scenario=default`);
    const before = await evalv(`(() => {
      const n = Array.from(document.querySelectorAll('[aria-pressed]'));
      return { count: n.length, pressed: n.filter(e => e.getAttribute('aria-pressed') === 'true').length };
    })()`);
    record('selection-toggle-exposed', before.count > 0, 'toggles=' + before.count);
    // Exactly one, not at most one. The invariant is that the current route is
    // expressed as a selection; `<= 1` accepted zero, so a console that had
    // lost its selection entirely — the state the toggle exists to show —
    // passed the check that was meant to notice it (a11y-test-attack §5).
    record('exactly-one-selection-at-load', before.pressed === 1, 'pressed=' + before.pressed);

    const clicked = await evalv(`(() => {
      const n = document.querySelector('[aria-pressed]');
      if (!n) return null;
      n.click();
      return { label: n.getAttribute('aria-label') || n.textContent.trim().slice(0, 40), hash: location.hash };
    })()`);
    await sleep(600);
    const afterClick = await evalv(`(() => {
      const n = Array.from(document.querySelectorAll('[aria-pressed]'));
      return { pressed: n.filter(e => e.getAttribute('aria-pressed') === 'true').length, hash: location.hash };
    })()`);
    record('click-sets-pressed', afterClick.pressed === 1, 'pressed=' + afterClick.pressed);

    if (afterClick.hash && afterClick.hash.length > 1) {
      await goto(`http://127.0.0.1:${port}/?scenario=default${afterClick.hash}`);
      const restored = await evalv(`(() => {
        const n = Array.from(document.querySelectorAll('[aria-pressed="true"]'));
        return { count: n.length, label: n[0] ? (n[0].getAttribute('aria-label') || n[0].textContent.trim().slice(0, 40)) : null, hash: location.hash };
      })()`);
      record('hash-restore-sets-pressed', restored.count === 1, 'pressed=' + restored.count + ' hash=' + String(restored.hash).slice(0, 30));
      record('hash-restore-same-node',
        !!clicked && !!restored.label && restored.label === clicked.label,
        `clicked=${String(clicked && clicked.label).slice(0, 24)} restored=${String(restored.label).slice(0, 24)}`);
    } else {
      // Observed 2026-12-03: selecting a route does not write location.hash, so
      // there is no deep link to restore from.
      //
      // Deliberately NOT a record(). This branch is only entered when
      // `!(afterClick.hash && afterClick.hash.length > 1)`, so any assertion
      // written here is true by construction — the old
      // `record('hash-deep-link-absent', true, ...)` reported a path as covered
      // that was never exercised, and inflated the denominator by one. It is
      // uncovered, and saying so is the honest state until selection writes a
      // hash. See a11y-test-attack-2026-12-04 §4.
      console.log('NOTE hash-deep-link-absent :: selection writes no hash; the '
        + 'restore path is unexercised, not verified');
    }

    const failed = results.filter(r => !r.ok);
    console.log(JSON.stringify({ results }, null, 2));
    for (const r of results) if (!r.ok) console.log('FAIL ' + r.id + ' :: ' + r.detail);
    console.log(`SUMMARY ${results.length - failed.length}/${results.length}`);
    return failed.length ? 1 : 0;
  } finally { chrome.kill('SIGTERM'); server.close(); }
}

main().then((c) => process.exit(c)).catch((e) => { console.log('ERR ' + String(e.message).slice(0, 60)); process.exit(2); });
