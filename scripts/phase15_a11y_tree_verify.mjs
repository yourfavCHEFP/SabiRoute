#!/usr/bin/env node
/**
 * Phase 15 — automated accessibility-tree verification for the admin console.
 *
 * WHAT THIS PROVES
 *   That the accessibility tree a screen reader actually reads carries the
 *   right roles, names, descriptions and states, and stays correct when the
 *   console degrades. The tree is dumped from a real Chromium page, attached
 *   to the real served app, over the real admin endpoints.
 *
 * WHAT THIS DOES NOT PROVE
 *   It is not a human screen-reader pass. It says nothing about speech
 *   ordering, verbosity settings, or whether a person can finish a task with
 *   VoiceOver or NVDA. That remains a separate, human-only item and must not
 *   be inferred from a green run here.
 *
 * DEPENDENCIES
 *   Node >= 22 (global WebSocket) and Google Chrome. No npm install, no
 *   Playwright, no outbound network. Everything talks to 127.0.0.1.
 *
 * USAGE
 *   PHASE15_ADMIN_KEY=<key> node scripts/phase15_a11y_tree_verify.mjs \
 *       [--url http://127.0.0.1:8099/admin/dashboard/] [--out <path>]
 *
 * Exit status: 0 all checks passed, 1 at least one failed, 2 setup error.
 */

import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME =
  process.env.PHASE15_CHROME ||
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const DEFAULT_URL = "http://127.0.0.1:8099/admin/dashboard/";
const CRED_KEY = "sabiroute.console.admincredential";
const BLOCKED = [
  "*://*/admin/health*",
  "*://*/admin/metrics*",
  "*://*/admin/latency*",
  "*://*/admin/errors*",
  "*://*/admin/usage*",
];

/* ------------------------------------------------------------------ args */

function parseArgs(argv) {
  const out = { url: DEFAULT_URL, outPath: null };
  for (let i = 2; i < argv.length; i += 1) {
    if (argv[i] === "--url") out.url = argv[++i];
    else if (argv[i] === "--out") out.outPath = argv[++i];
  }
  return out;
}

/* --------------------------------------------------------------- CDP glue */

class CDP {
  constructor(ws) {
    this.ws = ws;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id !== undefined) {
        const p = this.pending.get(msg.id);
        if (!p) return;
        this.pending.delete(msg.id);
        if (msg.error) p.reject(new Error(msg.method + ": " + msg.error.message));
        else p.resolve(msg.result);
        return;
      }
      const list = this.listeners.get(msg.method);
      if (list) for (const fn of list) fn(msg.params, msg.sessionId);
    });
  }

  static async connect(url) {
    const ws = new WebSocket(url);
    await new Promise((resolve, reject) => {
      ws.addEventListener("open", resolve, { once: true });
      ws.addEventListener("error", () => reject(new Error("CDP socket failed")), {
        once: true,
      });
    });
    return new CDP(ws);
  }

  send(method, params = {}, sessionId) {
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify(payload));
    });
  }

  on(method, fn) {
    const list = this.listeners.get(method) || [];
    list.push(fn);
    this.listeners.set(method, list);
  }

  once(method) {
    return new Promise((resolve) => {
      const fn = (params) => {
        const list = this.listeners.get(method) || [];
        this.listeners.set(
          method,
          list.filter((f) => f !== fn),
        );
        resolve(params);
      };
      this.on(method, fn);
    });
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* --------------------------------------------------------- page audit js */

/*
 * Runs in the page. Pure DOM inspection, no library: this is the set of
 * facts the AX tree cannot express on its own — broken IDREFs, focusable
 * content hidden from AT, unnamed controls, and the live-region inventory.
 */
const PAGE_AUDIT = String.raw`(() => {
  const out = { idrefs: [], focusableHidden: [], interactive: [],
                liveRegions: [], headings: [], panels: [], theme: null,
                navCurrent: [], ariaPressed: [] };
  const IDREF_ATTRS = ["aria-labelledby", "aria-describedby", "aria-controls",
                       "aria-activedescendant", "aria-owns", "aria-details"];
  const doc = document;

  for (const attr of IDREF_ATTRS) {
    for (const el of doc.querySelectorAll("[" + attr + "]")) {
      const raw = el.getAttribute(attr) || "";
      if (!raw.trim()) continue;
      const ids = raw.trim().split(/\s+/);
      const missing = ids.filter((id) => !doc.getElementById(id));
      out.idrefs.push({
        attr,
        value: raw.trim(),
        tag: el.tagName.toLowerCase(),
        cls: el.className || "",
        missing,
      });
    }
  }

  const FOCUSABLE = 'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])';
  for (const host of doc.querySelectorAll('[aria-hidden="true"]')) {
    const hidden = host.querySelectorAll(FOCUSABLE);
    if (hidden.length) {
      out.focusableHidden.push({
        tag: host.tagName.toLowerCase(),
        cls: host.className || "",
        contained: hidden.length,
      });
    }
    if (host.matches(FOCUSABLE)) {
      out.focusableHidden.push({
        tag: host.tagName.toLowerCase(),
        cls: host.className || "",
        contained: 1,
        self: true,
      });
    }
  }

  const nameOf = (el) => {
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return aria.trim();
    const labelled = el.getAttribute("aria-labelledby");
    if (labelled) {
      const text = labelled.split(/\s+/)
        .map((id) => (doc.getElementById(id) || {}).textContent || "")
        .join(" ").trim();
      if (text) return text;
    }
    if (el.tagName === "INPUT" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") {
      if (el.id) {
        const lab = doc.querySelector('label[for="' + el.id + '"]');
        if (lab && lab.textContent.trim()) return lab.textContent.trim();
      }
      const wrap = el.closest("label");
      if (wrap && wrap.textContent.trim()) return wrap.textContent.trim();
      const ph = el.getAttribute("placeholder");
      if (ph && ph.trim()) return ph.trim();
    }
    if (el.tagName === "BUTTON" || el.tagName === "A") {
      const t = (el.textContent || "").trim();
      if (t) return t;
      if (el.querySelector("svg title")) return el.querySelector("svg title").textContent.trim();
    }
    return "";
  };

  for (const el of doc.querySelectorAll('button, a[href], input:not([type="hidden"]), select, textarea')) {
    if (el.closest('[aria-hidden="true"]')) continue;
    const n = nameOf(el);
    if (!n) {
      out.interactive.push({
        tag: el.tagName.toLowerCase(),
        cls: el.className || "",
        id: el.id || "",
        type: el.getAttribute("type") || "",
      });
    }
  }

  for (const el of doc.querySelectorAll('[aria-live], [role="status"], [role="alert"]')) {
    out.liveRegions.push({
      id: el.id || "",
      cls: el.className || "",
      role: el.getAttribute("role") || "",
      live: el.getAttribute("aria-live") || "",
      atomic: el.getAttribute("aria-atomic") || "",
      text: (el.textContent || "").trim().slice(0, 200),
    });
  }

  for (const h of doc.querySelectorAll("h1,h2,h3,h4,h5,h6")) {
    out.headings.push({ level: Number(h.tagName.slice(1)), text: (h.textContent || "").trim() });
  }

  for (const p of doc.querySelectorAll("section.panel")) {
    const t = p.querySelector(".panel-title");
    const labelledby = p.getAttribute("aria-labelledby") || "";
    out.panels.push({
      title: t ? (t.textContent || "").trim() : "",
      labelledby,
      labelledbyText: labelledby
        ? (doc.getElementById(labelledby) || {}).textContent
          ? doc.getElementById(labelledby).textContent.trim()
          : ""
        : "",
      describedby: p.getAttribute("aria-describedby") || "",
      descText: (p.getAttribute("aria-describedby") || "")
        .split(/\s+/)
        .map((id) => (doc.getElementById(id) || {}).textContent || "")
        .join(" ")
        .trim()
        .slice(0, 200),
      role: p.getAttribute("role") || "",
    });
  }

  // The theme control is a native fieldset of radios, which is stronger than
  // an ARIA radiogroup: find it by its legend rather than by a role it does
  // not need to carry.
  const themed = [...doc.querySelectorAll("fieldset")].find((f) => {
    const lg = f.querySelector("legend");
    return lg && (lg.textContent || "").trim() === "Theme";
  });
  if (themed) {
    out.theme = {
      legend: "Theme",
      radios: [...themed.querySelectorAll('input[type="radio"]')].map((r) => {
        const lab = doc.querySelector('label[for="' + r.id + '"]');
        return {
          label: lab ? (lab.textContent || "").trim() : "",
          checked: r.checked === true,
        };
      }),
    };
  }

  out.navCurrent = [...doc.querySelectorAll('[aria-current="page"]')].map((el) => ({
    tag: el.tagName.toLowerCase(),
    text: (el.textContent || "").trim().slice(0, 60),
  }));

  out.ariaPressed = [...doc.querySelectorAll("[aria-pressed]")].map((el) => ({
    route: el.getAttribute("data-route") || "",
    pressed: el.getAttribute("aria-pressed"),
  }));

  return out;
})()`;

/* ------------------------------------------------------------- helpers */

function flattenAx(nodes) {
  return nodes.filter((n) => !n.ignored && n.role && n.role.value);
}

function axRoles(nodes, role) {
  return nodes.filter((n) => n.role.value === role);
}

function prop(node, name) {
  const p = (node.properties || []).find((x) => x.name === name);
  return p ? p.value.value : undefined;
}

/* --------------------------------------------------------------- runner */

async function waitFor(cdp, sessionId, expression, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const res = await cdp.send(
      "Runtime.evaluate",
      { expression, returnByValue: true, awaitPromise: false },
      sessionId,
    );
    if (res.result && res.result.value) return res.result.value;
    await sleep(200);
  }
  return null;
}

async function evaluate(cdp, sessionId, expression) {
  const res = await cdp.send(
    "Runtime.evaluate",
    { expression, returnByValue: true, awaitPromise: true, userGesture: true },
    sessionId,
  );
  if (res.exceptionDetails) {
    throw new Error(
      "page evaluation failed: " +
        (res.exceptionDetails.text || "unknown") +
        " " +
        JSON.stringify(res.exceptionDetails.exception || {}),
    );
  }
  return res.result.value;
}

async function getAx(cdp, sessionId) {
  const res = await cdp.send("Accessibility.getFullAXTree", {}, sessionId);
  return res.nodes;
}

/* The AX tree can lag the DOM by a frame after a rebuild, so a state that
   should have disappeared is polled rather than sampled once. */
async function pressedRoutes(cdp, sessionId) {
  const nodes = flattenAx(await getAx(cdp, sessionId)).filter(
    (n) =>
      n.role.value === "button" &&
      prop(n, "pressed") === "true" &&
      n.backendDOMNodeId !== undefined,
  );
  const out = [];
  for (const n of nodes) {
    try {
      const { node } = await cdp.send(
        "DOM.describeNode",
        { backendNodeId: n.backendDOMNodeId },
        sessionId,
      );
      const attrs = {};
      const raw = node.attributes || [];
      for (let i = 0; i < raw.length; i += 2) attrs[raw[i]] = raw[i + 1];
      out.push({
        name: n.name ? n.name.value : "",
        dataRoute: attrs["data-route"] || null,
      });
    } catch {
      /* the node was rebuilt between the tree read and the describe */
    }
  }
  return out;
}

/* Structural AX roots: the document itself, not controls. This is the only
   exclusion the focusable census makes. */
const STRUCTURAL_ROLES = new Set(["RootWebArea", "WebArea", "document"]);

/* Every focusable control, enumerated from the ACCESSIBILITY TREE rather than
   from a selector list, each with its computed box.

   The selector form (button, a[href], input, select, textarea) could only see
   controls someone had already thought to list, which is how a guard stops
   guarding. The tree is what a screen reader actually reads, so a control added
   tomorrow appears here without anyone editing this file — and a control that
   is exposed to assistive technology but has no name, or no box on screen, is
   caught by the same pass. */
async function focusableCensus(cdp, sessionId) {
  // RootWebArea is marked focusable but is the document itself, not a control;
  // it has no box because it has no rendered surface of its own.
  const nodes = flattenAx(await getAx(cdp, sessionId)).filter(
    (n) =>
      n.backendDOMNodeId !== undefined &&
      !n.ignored &&
      !STRUCTURAL_ROLES.has(n.role && n.role.value) &&
      prop(n, "focusable") === true,
  );
  const out = [];
  for (const n of nodes) {
    const entry = {
      role: n.role && n.role.value,
      name: (n.name && n.name.value) || "",
      w: 0,
      h: 0,
      tag: null,
    };
    try {
      const { object } = await cdp.send(
        "DOM.resolveNode",
        { backendNodeId: n.backendDOMNodeId },
        sessionId,
      );
      const r = await cdp.send(
        "Runtime.callFunctionOn",
        {
          objectId: object.objectId,
          functionDeclaration:
            // A radio or checkbox is drawn by its label, and these are clipped
            // to nothing on purpose — so the box to judge is the label's, not
            // the input's. `rendered` distinguishes "no box because it is in a
            // hidden view" from "no box although it is on screen", which are
            // not the same failure.
            "function () {" +
            " let t = this;" +
            " if (this.tagName === 'INPUT' && this.labels && this.labels[0]) { t = this.labels[0]; }" +
            " const b = t.getBoundingClientRect();" +
            " return { w: b.width, h: b.height, rendered: t.getClientRects().length > 0," +
            " tag: this.tagName.toLowerCase() };" +
            "}",
          returnByValue: true,
        },
        sessionId,
      );
      if (r && r.result && r.result.value) Object.assign(entry, r.result.value);
    } catch {
      /* the node was rebuilt between the tree read and the box read: the box
         stays 0 and the entry is reported rather than silently dropped */
    }
    out.push(entry);
  }
  return out;
}

/* Reduced motion, computed. Emulate the media feature and ask the page which
   CSS animations are still running — rather than grepping the stylesheet for
   the token `animation: none`, which would pass whether or not the override
   actually covers the animated selector. */
async function reducedMotionCensus(cdp, sessionId) {
  await cdp.send(
    "Emulation.setEmulatedMedia",
    { features: [{ name: "prefers-reduced-motion", value: "reduce" }] },
    sessionId,
  );
  await new Promise((resolve) => setTimeout(resolve, 300));
  const running = await evaluate(
    cdp,
    sessionId,
    `(() => {
      const anims = document.getAnimations ? document.getAnimations() : [];
      return anims
        .filter(a => a.playState === 'running' && !(a instanceof CSSTransition))
        .map(a => a.animationName || a.id || 'unnamed')
        .slice(0, 12);
    })()`,
  );
  await cdp.send("Emulation.setEmulatedMedia", { features: [] }, sessionId);
  return running || [];
}

/* The focus ring, measured on the real thing: Tab through the document and ask
   each focused control what it is drawing. An outline, a box-shadow, or a
   stroke on a descendant (the SVG controls ring their shape, not their <g>)
   all count. A stylesheet read cannot tell whether an `outline: none` rule has
   been left without a replacement, which is the failure mode here. */
/* The focus ring, measured on real keyboard focus.

   Two instrument bugs had to be fixed before this could measure anything, and
   both are recorded here because either one silently produces a false result:

   1. Without Emulation.setFocusEmulationEnabled, a headless page does not take
      key events and the Tab walk stops at one stop.
   2. Tab is a non-printing key: it must be dispatched as rawKeyDown, not
      keyDown, or focus does not advance.

   The indicator is also often NOT on the focused element — `.rail-search
   input` sets outline:none and rings via its label's :focus-within, and the
   SVG nodes ring a descendant <rect>. So a signature spans the element, up to
   two ancestors and the first stroked descendant, and a ring counts only as a
   CHANGE between focused and unfocused. Presence alone would let a permanent
   border pass as a ring. */
const FOCUS_SIG = `(el => { const parts = []; let n = el, d = 0;
  while (n && n.nodeType === 1 && d < 3) {
    const cs = getComputedStyle(n);
    parts.push(d + ':' + cs.outlineStyle + ':' + cs.outlineWidth + ':' + cs.boxShadow + ':' + cs.borderColor);
    // Collect EVERY stroked descendant, not just the first: the hub paints
    // .hub-ring (permanent, never changes) before .hub-core (which does change
    // on focus), so stopping at the first stroke reported a false negative.
    let hits = 0;
    for (const c of n.querySelectorAll('*')) {
      if (hits >= 40) { break; }
      const c2 = getComputedStyle(c);
      if (c2.stroke && c2.stroke !== 'none' && parseFloat(c2.strokeWidth || '0') > 0) {
        parts.push(d + 's:' + c2.stroke + ':' + c2.strokeWidth); hits += 1;
      }
    }
    n = n.parentElement; d += 1;
  }
  return parts.join('|'); })`;

async function focusRingCensus(cdp, sessionId) {
  await cdp.send("Emulation.setFocusEmulationEnabled", { enabled: true }, sessionId);
  await evaluate(cdp, sessionId, `(() => {
    document.querySelectorAll('[data-fp]').forEach((e) => e.removeAttribute('data-fp'));
    window.__fp = [];
    if (document.activeElement) { document.activeElement.blur(); }
    return true;
  })()`);

  let repeats = 0;
  for (let i = 0; i < 90 && repeats < 4; i += 1) {
    for (const type of ["rawKeyDown", "keyUp"]) {
      await cdp.send(
        "Input.dispatchKeyEvent",
        { type, key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9 },
        sessionId,
      );
    }
    const v = await evaluate(cdp, sessionId, `(() => {
      const el = document.activeElement;
      if (!el || el === document.body) { return null; }
      // Dedup by ELEMENT IDENTITY, not by tag/class: the nav links share a
      // class and have no id, so a class-keyed key called them duplicates and
      // ended the walk after 8 stops.
      if (el.hasAttribute('data-fp')) { return { dup: true }; }
      const idx = window.__fp.length;
      el.setAttribute('data-fp', String(idx));
      window.__fp.push({
        label: (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 40),
        sig: (${FOCUS_SIG})(el),
      });
      return { dup: false, idx: idx };
    })()`);
    if (!v || v.dup) { repeats += 1; continue; }
    repeats = 0;
  }

  await evaluate(cdp, sessionId,
    "(() => { if (document.activeElement) document.activeElement.blur(); return true; })()");

  return await evaluate(cdp, sessionId, `(() => {
    const out = [];
    for (const el of document.querySelectorAll('[data-fp]')) {
      const rec = window.__fp[Number(el.getAttribute('data-fp'))];
      const idleSig = (${FOCUS_SIG})(el);
      out.push({ label: rec ? rec.label : '', ring: !!rec && rec.sig !== idleSig });
      el.removeAttribute('data-fp');
    }
    return out;
  })()`);
}

async function main() {
  const args = parseArgs(process.argv);
  const key = process.env.PHASE15_ADMIN_KEY || "";
  if (!key) {
    console.error("setup error: PHASE15_ADMIN_KEY is not set");
    return 2;
  }
  if (!existsSync(CHROME)) {
    console.error("setup error: Chrome not found at " + CHROME);
    return 2;
  }

  const profile = mkdtempSync(join(tmpdir(), "p15-a11y-"));
  const chrome = spawn(
    CHROME,
    [
      "--headless=new",
      "--remote-debugging-port=0",
      "--user-data-dir=" + profile,
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-gpu",
      "--hide-scrollbars",
      "--window-size=1440,900",
      "about:blank",
    ],
    { stdio: "ignore" },
  );

  const results = [];
  const record = (id, title, ok, detail) => {
    results.push({ id, title, ok, detail });
    console.log(`${ok ? "PASS" : "FAIL"}  ${id}  ${title}`);
    if (!ok && detail) console.log("        " + JSON.stringify(detail));
  };

  let cdp = null;
  let sessionId = null;

  try {
    // Wait for the port file Chrome writes once the devtools endpoint is up.
    const portFile = join(profile, "DevToolsActivePort");
    const deadline = Date.now() + 15000;
    while (!existsSync(portFile) && Date.now() < deadline) await sleep(100);
    if (!existsSync(portFile)) throw new Error("Chrome did not expose a devtools port");
    const port = readFileSync(portFile, "utf8").split("\n")[0].trim();

    const version = await (
      await fetch(`http://127.0.0.1:${port}/json/version`)
    ).json();
    cdp = await CDP.connect(version.webSocketDebuggerUrl);

    const target = await cdp.send("Target.createTarget", { url: "about:blank" });
    const attached = await cdp.send("Target.attachToTarget", {
      targetId: target.targetId,
      flatten: true,
    });
    sessionId = attached.sessionId;

    await cdp.send("Page.enable", {}, sessionId);
    await cdp.send("Runtime.enable", {}, sessionId);
    await cdp.send("Network.enable", {}, sessionId);
    await cdp.send("DOM.enable", {}, sessionId);
    await cdp.send("Accessibility.enable", {}, sessionId);

    // Seed the credential for this origin. sessionStorage needs an origin
    // first, so land on the dashboard once, write the key, then reload.
    const loaded = cdp.once("Page.loadEventFired");
    await cdp.send("Page.navigate", { url: args.url }, sessionId);
    await loaded;

    await evaluate(
      cdp,
      sessionId,
      `window.sessionStorage.setItem(${JSON.stringify(CRED_KEY)}, ${JSON.stringify(key)}); true`,
    );

    const reloaded = cdp.once("Page.loadEventFired");
    await cdp.send("Page.reload", { ignoreCache: true }, sessionId);
    await reloaded;

    const settled = await waitFor(
      cdp,
      sessionId,
      `document.querySelectorAll("section.panel").length >= 5`,
    );
    record("A0", "console renders its panels", Boolean(settled), {
      settled: Boolean(settled),
    });

    /* ---- live state: the tree a screen reader gets on a good load ---- */

    const audit = await evaluate(cdp, sessionId, PAGE_AUDIT);
    const ax = flattenAx(await getAx(cdp, sessionId));

    // 1. The rail is a landmark a screen reader can jump to, and exactly one
    //    view is marked as the current page.
    const navs = axRoles(ax, "complementary");
    const nav = navs.find((n) => (n.name ? n.name.value : "") === "Console navigation");
    const currentLinks = audit.navCurrent;
    record(
      "A1",
      "rail is a named landmark and marks exactly one current view",
      Boolean(nav) && currentLinks.length === 1,
      { landmarks: navs.length, currentLinks },
    );

    // 2. Every panel is named by its own title and that title is also a
    //    level-2 heading, so landmark and heading navigation both reach it.
    const regions = axRoles(ax, "region").map((n) => (n.name ? n.name.value : ""));
    const panelTitles = audit.panels.map((p) => p.title);
    const unnamedPanels = audit.panels.filter(
      (p) => !p.labelledby || p.labelledbyText !== p.title,
    );
    const h2 = audit.headings.filter((h) => h.level === 2).map((h) => h.text);
    const missingH2 = panelTitles.filter((t) => !h2.includes(t));
    record(
      "A2",
      "every panel is labelled by its own level-2 title heading",
      unnamedPanels.length === 0 && missingH2.length === 0 && panelTitles.length > 0,
      {
        unnamedPanels: unnamedPanels.map((p) => ({
          title: p.title,
          labelledby: p.labelledby,
          text: p.labelledbyText,
        })),
        missingH2,
        panels: panelTitles.length,
      },
    );

    // 3. Heading levels never skip.
    const skips = [];
    for (let i = 1; i < audit.headings.length; i += 1) {
      if (audit.headings[i].level > audit.headings[i - 1].level + 1) {
        skips.push(`${audit.headings[i - 1].level}->${audit.headings[i].level}`);
      }
    }
    record("A3", "heading levels do not skip", skips.length === 0, { skips });

    // 4. No dangling IDREF: every ARIA relationship resolves.
    const broken = audit.idrefs.filter((r) => r.missing.length);
    record("A4", "every ARIA IDREF resolves to a real element", broken.length === 0, {
      broken,
      checked: audit.idrefs.length,
    });

    // 5. Nothing focusable is hidden from assistive technology.
    record(
      "A5",
      "no focusable control is inside aria-hidden",
      audit.focusableHidden.length === 0,
      { focusableHidden: audit.focusableHidden },
    );

    // 6. Every interactive control has an accessible name.
    const rawFocusables = await focusableCensus(cdp, sessionId);
    const focusables = {
      total: rawFocusables.length,
      unnamed: rawFocusables.filter((f) => !String(f.name || "").trim()),
      // Only a control that is actually on screen must have a box. One inside a
      // view that is display:none has none by design, and calling that a defect
      // would be the same mistake as measuring a radio instead of its label.
      boxless: rawFocusables.filter((f) => f.rendered && !(f.w > 0 && f.h > 0)),
    };
    const rings = await focusRingCensus(cdp, sessionId);
    const ringless = rings.filter((r) => !r.ring);
    record(
      "A15",
      "every keyboard-focusable control shows a computed focus indicator",
      rings.length >= 10 && ringless.length === 0,
      { stops: rings.length, ringless: ringless.slice(0, 8) },
    );

    record(
      "A6",
      "every focusable control in the accessibility tree has a name and a computed box",
      focusables.unnamed.length === 0 && focusables.boxless.length === 0,
      {
        focusables: focusables.total,
        unnamed: focusables.unnamed.slice(0, 6),
        boxless: focusables.boxless.slice(0, 6),
      },
    );

    // 7. The polite live region exists and is wired for atomic announcement.
    const announcer = audit.liveRegions.find((r) => r.id === "announcer");
    record(
      "A7",
      "#announcer is a polite, atomic status region",
      Boolean(announcer) && announcer.live === "polite" && announcer.atomic === "true",
      { announcer },
    );

    // 8. Theme control is a named radiogroup with exactly one checked radio.
    const theme = audit.theme;
    const checkedCount = theme ? theme.radios.filter((r) => r.checked).length : -1;
    record(
      "A8",
      "theme control is a legend-named fieldset with exactly one checked radio",
      Boolean(theme) &&
        theme.radios.length === 3 &&
        checkedCount === 1 &&
        theme.radios.every((r) => r.label),
      { theme },
    );

    /* ---- degraded state: the stale path, announced ---- */

    await cdp.send("Network.setBlockedURLs", { urls: BLOCKED }, sessionId);
    await evaluate(
      cdp,
      sessionId,
      `(() => {
         const b = [...document.querySelectorAll("button")]
           .find((x) => (x.textContent || "").trim() === "Refresh");
         if (b) b.click();
         return !!b;
       })()`,
    );
    const wentStale = await waitFor(
      cdp,
      sessionId,
      `[...document.querySelectorAll("section.panel")].some((p) => {
         const id = p.getAttribute("aria-describedby");
         if (!id) return false;
         const d = document.getElementById(id);
         return d && /stale/i.test(d.textContent || "");
       })`,
      25000,
    );

    const staleAudit = await evaluate(cdp, sessionId, PAGE_AUDIT);
    const stalePanels = staleAudit.panels.filter((p) => /stale/i.test(p.descText));
    record(
      "A9",
      "a failed refresh marks panels stale in text a screen reader can read",
      Boolean(wentStale) && stalePanels.length > 0,
      {
        wentStale: Boolean(wentStale),
        stalePanels: stalePanels.map((p) => ({ title: p.title, desc: p.descText })),
      },
    );

    const announced = await waitFor(
      cdp,
      sessionId,
      `(() => {
         const a = document.getElementById("announcer");
         return a && a.textContent.trim().length > 0 ? a.textContent.trim() : false;
       })()`,
      10000,
    );
    record(
      "A10",
      "the degraded refresh is announced through the live region",
      Boolean(announced),
      { announced },
    );

    /* ---- keyboard: Escape clears selection ---- */

    await cdp.send("Network.setBlockedURLs", { urls: [] }, sessionId);
    await evaluate(
      cdp,
      sessionId,
      `(() => {
         const b = [...document.querySelectorAll("button")]
           .find((x) => (x.textContent || "").trim() === "Refresh");
         if (b) b.click();
         return !!b;
       })()`,
    );
    await sleep(1500);

    const focusable = await evaluate(
      cdp,
      sessionId,
      `(() => {
         const n = document.querySelector('[data-route][role="button"]');
         if (!n) return null;
         const route = n.getAttribute("data-route");
         n.focus();
         n.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
         return route;
       })()`,
    );
    const selected = await waitFor(
      cdp,
      sessionId,
      `(() => {
         const n = document.querySelector('[data-route][aria-pressed="true"]');
         return n ? n.getAttribute("data-route") : false;
       })()`,
      5000,
    );
    record(
      "A11",
      "Enter on a map node sets aria-pressed on that same route",
      Boolean(focusable) && selected === focusable,
      { focusable, selected },
    );

    // The DOM attribute is what we wrote; the AX tree is what a screen reader
    // reads. Assert the pressed state survives into the tree.
    // Identify the map node by its own data-route, not by label text: the
    // quick-start chips are toggle buttons too and can share a route name.
    const pressedAfterSelect = await pressedRoutes(cdp, sessionId);
    const pressedMapNode = pressedAfterSelect.find((p) => p.dataRoute === focusable);
    record(
      "A12",
      "the pressed route is reported as pressed in the accessibility tree",
      Boolean(pressedMapNode),
      { pressedButtons: pressedAfterSelect, target: focusable },
    );

    await evaluate(
      cdp,
      sessionId,
      `document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
       document.activeElement && document.activeElement.dispatchEvent(
         new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); true`,
    );
    const cleared = await waitFor(
      cdp,
      sessionId,
      `!document.querySelector('[data-route][aria-pressed="true"]')`,
      5000,
    );
    let stillPressed = null;
    const escDeadline = Date.now() + 5000;
    while (Date.now() < escDeadline) {
      stillPressed =
        (await pressedRoutes(cdp, sessionId)).find((p) => p.dataRoute === focusable) ||
        null;
      if (!stillPressed) break;
      await sleep(150);
    }
    record(
      "A13",
      "Escape clears the selection in the DOM and in the accessibility tree",
      Boolean(cleared) && !stillPressed,
      { cleared: Boolean(cleared), stillPressed },
    );

    /* ---- final tree, for the evidence record ---- */

    const finalAx = flattenAx(await getAx(cdp, sessionId));
    const stillRunning = await reducedMotionCensus(cdp, sessionId);
    record(
      "A14",
      "no CSS animation keeps running under prefers-reduced-motion",
      stillRunning.length === 0,
      { running: stillRunning },
    );

    /* ---- A16: every Tier A view renders a panel with a title ----
       The Tier A surfaces shipped as endpoints before they shipped as views,
       so "the console can see it" needed its own check. A view that renders
       nothing is worse than a missing nav entry: it looks like an empty
       reading. Each one is visited by hash, the way the rail links navigate. */
    // Each view is checked against the titles it is supposed to own. Waiting
    // only for "some panel rendered" would pass on a broken hash: the console
    // falls back to its first view, which renders panels of its own, and the
    // check would go green on a view that never appeared.
    const TIER_A_VIEWS = [
      { view: "chains", titles: ["Fallback chains"] },
      { view: "traces", titles: ["Request traces"] },
      { view: "spend", titles: ["Price table", "Observed spend"] },
      { view: "cooldowns", titles: ["Health and cooldowns"] },
      { view: "protocol", titles: ["Protocol compatibility", "Compression policy"] },
      { view: "webhooks", titles: ["Event webhooks"] },
      { view: "keys", titles: ["API keys"] },
      { view: "endpoints", titles: ["Endpoints"] },
      { view: "compare", titles: ["Parallel compare"] },
      // TBR-17: two read-only joins over state the gateway already holds.
      { view: "radar", titles: ["Radar"] },
      { view: "tools", titles: ["Tool catalog"] },
      // TBR-18 slice 2: the same radar rows read by provider, plus the
      // per-gate concurrency table that must never be summed.
      { view: "providers", titles: ["Providers", "Concurrency gates"] },
      // TBR-18 slice 3: the restart-scoped register, grouped.
      { view: "flags", titles: ["Feature flags"] },
    ];
    // FS-014 (phase 46.3): the read-only seat panel mounts only while the
    // seat dashboard is switched on, so it joins the census conditionally
    // on the same console payload that gates the nav row. With the switch
    // off the view and its nav entry are absent, which is the contract.
    const seatsOn = await evaluate(
      cdp,
      sessionId,
      "fetch('/admin/console', { headers: { Authorization: 'Bearer ' + (window.sessionStorage.getItem('sabiroute.console.admincredential') || '') } }).then(function (r) { return r.json(); }).then(function (d) { return d.seat_dashboard_enabled === true; }).catch(function () { return false; })",
    ).catch(function () { return false; });
    if (seatsOn) {
      TIER_A_VIEWS.push({ view: "seats", titles: ["Seats"] });
    }
    const tierA = [];
    for (const spec of TIER_A_VIEWS) {
      await evaluate(
        cdp,
        sessionId,
        `window.location.hash = ${JSON.stringify("#" + spec.view)}; true`,
      );
      // The rail marks the current view, so this also proves the nav entry
      // exists and that the view is reachable by keyboard-free navigation.
      const current = await waitFor(
        cdp,
        sessionId,
        `(function () {
           var a = document.querySelector('[data-a11y-key="nav:${spec.view}"]');
           return Boolean(a) && a.getAttribute("aria-current") === "page";
         })()`,
        10000,
      );
      const titled = current
        ? await evaluate(
            cdp,
            sessionId,
            `Array.prototype.map.call(
               document.querySelectorAll("main section.panel h2.panel-title"),
               function (h) { return (h.textContent || "").trim(); }
             )`,
          )
        : [];
      const missing = spec.titles.filter((title) => !titled.includes(title));
      tierA.push({
        view: spec.view,
        ok: Boolean(current) && missing.length === 0,
        missing,
        titles: titled,
      });
    }
    // Leave the console where it started, so the evidence record describes the
    // default view rather than whichever one the loop ended on.
    await evaluate(cdp, sessionId, `window.location.hash = "#overview"; true`);
    await waitFor(cdp, sessionId, `window.location.hash === "#overview"`, 5000);
    record(
      "A16",
      "every Tier A view renders a panel with its own title",
      tierA.every((v) => v.ok),
      { views: tierA },
    );

    // The census asserts its own size. A check that silently disappears — a
    // rename, an early return, a swallowed exception — leaves the run green
    // with less coverage than it claims, which is the exact failure this suite
    // exists to catch (a11y-test-attack-2026-12-04 §2). EXPECTED_CHECKS is
    // deliberately a literal: bumping it is a conscious act, and forgetting to
    // is the thing being made impossible.
    const EXPECTED_CHECKS = 18;
    if (results.length + 1 !== EXPECTED_CHECKS) {
      results.push({
        id: "Z0",
        ok: false,
        detail: `this run executed ${results.length + 1} checks but the census declares ${EXPECTED_CHECKS} — a check was added or lost without updating EXPECTED_CHECKS`,
      });
    } else {
      results.push({
        id: "Z0",
        ok: true,
        detail: `ran the declared complement of ${EXPECTED_CHECKS} checks`,
      });
    }

    const summary = {
      generatedAt: new Date().toISOString(),
      url: args.url,
      chrome: version.Browser,
      protocol: version["Protocol-Version"],
      roleCounts: finalAx.reduce((acc, n) => {
        acc[n.role.value] = (acc[n.role.value] || 0) + 1;
        return acc;
      }, {}),
      namedRegions: regions,
      headings: audit.headings,
      liveRegions: audit.liveRegions,
      checks: results,
      passed: results.filter((r) => r.ok).length,
      failed: results.filter((r) => !r.ok).length,
      scope:
        "Automated accessibility-tree inspection only. Not a human screen-reader pass: " +
        "speech ordering, verbosity and task completion with VoiceOver/NVDA remain unverified.",
    };

    if (args.outPath) {
      writeFileSync(args.outPath, JSON.stringify(summary, null, 2) + "\n");
      console.log("\nevidence written to " + args.outPath);
    }

    console.log(
      `\n${summary.passed}/${results.length} checks passed` +
        (summary.failed ? `, ${summary.failed} failed` : ""),
    );
    return summary.failed ? 1 : 0;
  } finally {
    if (cdp) {
      try {
        await cdp.send("Browser.close");
      } catch {
        /* socket may already be gone */
      }
    }
    chrome.kill("SIGKILL");
    await sleep(200);
    rmSync(profile, { recursive: true, force: true });
  }
}

main()
  .then((code) => process.exit(code))
  .catch((err) => {
    console.error("harness error: " + (err && err.stack ? err.stack : err));
    process.exit(1);
  });
