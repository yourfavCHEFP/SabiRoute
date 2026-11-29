/* ============================================================
   SabiRoute Console - v3
   Vanilla IIFE. No framework, no build step, no external asset.
   DOM is built with createElement/textContent only.
   Read-only except the two explicit gateway lifecycle calls.
   ============================================================ */
(function () {
  "use strict";

  var STORE_KEY = "sabiroute.console.admincredential";
  var POLL_MS = 15000;
  var DASH = "—";

  var ENDPOINTS = {
    health: "/admin/health",
    metrics: "/admin/metrics",
    latency: "/admin/latency",
    errors: "/admin/errors",
    usage: "/admin/usage",
    recent: "/admin/requests/recent",
    caps: "/admin/gateway/capabilities"
  };

  var VIEWS = [
    { id: "overview", group: "Console", title: "Overview", sub: "Verdict and totals", icon: "pulse" },
    { id: "routing",  group: "Console", title: "Routing",  sub: "Deployment table",   icon: "route" },
    { id: "latency",  group: "Console", title: "Latency",  sub: "Sorted by average",  icon: "clock" },
    { id: "errors",   group: "Observe", title: "Errors",   sub: "Classified failures", icon: "alert" },
    { id: "tokens",   group: "Observe", title: "Tokens",   sub: "Usage by model",     icon: "coins" }
  ];

  var COLUMNS = [
    { key: "route", label: "Route", cls: "route" },
    { key: "state", label: "State" },
    { key: "ok",    label: "OK",   cls: "num" },
    { key: "fail",  label: "Fail", cls: "num" },
    { key: "rel",   label: "Rel",  cls: "num" },
    { key: "avg",   label: "Avg",  cls: "num" },
    { key: "last",  label: "Last", cls: "num" },
    { key: "hold",  label: "Hold", cls: "num" }
  ];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) { n.className = cls; }
    if (text !== undefined && text !== null) { n.textContent = String(text); }
    return n;
  }
  function clear(n) { while (n.firstChild) { n.removeChild(n.firstChild); } return n; }

  var SVGNS = "http://www.w3.org/2000/svg";
  var ICONS = {
    pulse: "M2 12h4l3-7 4 14 3-7h6",
    route: "M4 18h5a4 4 0 0 0 4-4V7a3 3 0 0 1 3-3h4M4 6h4M18 18h2",
    clock: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0",
    alert: "M12 3 2 20h20L12 3zM12 9v5M12 17h.01",
    coins: "M4 8c0-2 3.6-3 8-3s8 1 8 3-3.6 3-8 3-8-1-8-3zM4 8v8c0 2 3.6 3 8 3s8-1 8-3V8",
    shield: "M12 3 5 6v6c0 4 3 7 7 9 4-2 7-5 7-9V6l-7-3z",
    search: "M11 19a8 8 0 1 1 0-16 8 8 0 0 1 0 16zM21 21l-4.3-4.3",
    hub: "M12 3v4M12 17v4M3 12h4M17 12h4M12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    server: "M4 5h16v6H4zM4 15h16v4H4zM8 8h.01M8 17h.01",
    clockup: "M12 7v5l4 2M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18z"
  };
  function icon(name, size) {
    var s = document.createElementNS(SVGNS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("width", String(size || 16));
    s.setAttribute("height", String(size || 16));
    s.setAttribute("fill", "none");
    s.setAttribute("stroke", "currentColor");
    s.setAttribute("stroke-width", "1.7");
    s.setAttribute("stroke-linecap", "round");
    s.setAttribute("stroke-linejoin", "round");
    s.setAttribute("aria-hidden", "true");
    var p = document.createElementNS(SVGNS, "path");
    p.setAttribute("d", ICONS[name] || ICONS.pulse);
    s.appendChild(p);
    return s;
  }

  function readKey() {
    try { return window.sessionStorage.getItem(STORE_KEY) || ""; } catch (e) { return ""; }
  }
  function writeKey(v) {
    try {
      if (v) { window.sessionStorage.setItem(STORE_KEY, v); }
      else { window.sessionStorage.removeItem(STORE_KEY); }
    } catch (e) { /* storage blocked: value stays in memory for this load only */ }
  }

  function getJSON(path) {
    var key = readKey();
    var headers = { Accept: "application/json" };
    if (key) { headers.Authorization = "Bearer " + key; }
    return fetch(path, {
      method: "GET",
      headers: headers,
      credentials: "omit",
      cache: "no-store"
    }).then(function (res) {
      if (res.status === 401 || res.status === 403) {
        writeKey("");
        var err = new Error("credential rejected");
        err.code = "AUTH";
        throw err;
      }
      if (!res.ok) {
        var e2 = new Error("HTTP " + res.status);
        e2.code = "HTTP";
        e2.status = res.status;
        throw e2;
      }
      return res.json();
    });
  }

  function isObj(v) { return v !== null && typeof v === "object"; }

  function toRecords(payload) {
    if (!payload) { return []; }
    if (Array.isArray(payload)) { return payload.filter(isObj); }
    if (!isObj(payload)) { return []; }
    var out = [];
    var keys = Object.keys(payload);
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i], v = payload[k];
      if (!isObj(v)) { continue; }
      var rec = {};
      var inner = Object.keys(v);
      for (var j = 0; j < inner.length; j++) { rec[inner[j]] = v[inner[j]]; }
      if (rec.route === undefined) { rec.route = rec.model || rec.model_name || rec.name || k; }
      if (rec.key === undefined) { rec.key = k; }
      out.push(rec);
    }
    return out;
  }

  function toCountRecords(payload) {
    if (!payload) { return []; }
    if (Array.isArray(payload)) { return payload.filter(isObj); }
    if (!isObj(payload)) { return []; }
    var out = [];
    var keys = Object.keys(payload);
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i], v = payload[k], rec = {};
      if (isObj(v)) {
        for (var j in v) { if (Object.prototype.hasOwnProperty.call(v, j)) { rec[j] = v[j]; } }
      } else {
        var n = num(v);
        if (n === null) { continue; }
        rec.count = n;
        rec.total = n;
        rec.total_tokens = n;
      }
      if (rec.name === undefined) { rec.name = k; }
      if (rec.model === undefined) { rec.model = rec.model_name || k; }
      if (rec.route === undefined) { rec.route = rec.model_name || k; }
      if (rec.key === undefined) { rec.key = k; }
      out.push(rec);
    }
    return out;
  }

  function num(v) {
    if (typeof v === "number" && isFinite(v)) { return v; }
    if (typeof v === "string" && v !== "" && isFinite(Number(v))) { return Number(v); }
    return null;
  }
  function fmt(v) {
    var n = num(v);
    if (n === null) { return DASH; }
    if (Math.abs(n) >= 10000) { return n.toLocaleString("en-US"); }
    return String(n);
  }
  function pick(rec, names) {
    for (var i = 0; i < names.length; i++) {
      if (rec[names[i]] !== undefined && rec[names[i]] !== null) { return rec[names[i]]; }
    }
    return null;
  }
  function stateOf(rec) {
    var raw = pick(rec, ["state", "status", "health", "deployment_state"]);
    if (raw === null) {
      // /admin/health reports booleans (healthy, available) and a cooldown
      // timestamp, never a state string. Read them rather than guessing.
      var until = pick(rec, ["cooldown_until", "hold_until"]);
      if (until) {
        var ts = Date.parse(until);
        if (!isNaN(ts) && ts > Date.now()) { return { label: "held", tone: "warn" }; }
      }
      var avail = pick(rec, ["available", "is_available"]);
      var healthy = pick(rec, ["healthy", "is_healthy"]);
      if (avail === false || healthy === false) { return { label: "down", tone: "bad" }; }
      if (avail === true || healthy === true) { return { label: "up", tone: "up" }; }
      return { label: "unknown", tone: "unknown" };
    }
    var s = String(raw).toLowerCase();
    if (s === "up" || s === "healthy" || s === "ok" || s === "active") { return { label: "up", tone: "up" }; }
    if (s === "down" || s === "error" || s === "failed" || s === "unavailable") { return { label: "down", tone: "bad" }; }
    if (s === "held" || s === "cooldown" || s === "degraded" || s === "recent") { return { label: "held", tone: "warn" }; }
    return { label: s, tone: "unknown" };
  }

  var state = {
    view: "overview",
    data: null,
    error: null,
    keyRejected: false,
    // {restart, shutdown, reason} from /admin/gateway/capabilities, which
    // evaluates all three lifecycle gates server-side. null until the first
    // poll lands, and null again if that call itself failed.
    caps: null,
    updatedAt: null,
    filter: "",
    // Topology selection is local and cheap. Only `filter` touches the table.
    sel: "",
    hover: "",
    // Successes observed in the *previous* health snapshot, per route. The
    // health payload is cumulative, so "ok this poll" is a difference between
    // two real measurements and never an invented number. On the first poll
    // there is no previous sample, so the delta is unknown (null) and the
    // spoke gets no packet.
    okPrev: {},
    okNow: {},
    qsModel: "",
    lastReqTs: null,
    reqFresh: false,
    // Lifecycle reconnect state. A failed reconnect is remembered so the
    // banner can say so instead of spinning forever.
    reconnecting: false,
    reconnectFailed: false,
    reconnectBanner: "",
    reconnectUntil: 0
  };

  // Cumulative-success deltas, recomputed once per successful poll.
  function updateOkDeltas() {
    var deps = deployments(), next = {}, delta = {};
    for (var i = 0; i < deps.length; i++) {
      var name = String(pick(deps[i], ["route", "model", "model_name", "name", "key"]) || "");
      if (!name) { continue; }
      var total = num(pick(deps[i], ["total_successes", "successes"]));
      next[name] = total;
      if (total === null) { delta[name] = null; continue; }
      var prev = state.okPrev[name];
      delta[name] = (typeof prev === "number") ? Math.max(0, total - prev) : null;
    }
    state.okPrev = next;
    state.okNow = delta;
  }

  var railEl = document.getElementById("rail");
  var stageEl = document.getElementById("stage");
  var toastEl = document.getElementById("toast");
  var toastTimer = null;

  function toast(msg) {
    if (!toastEl) { return; }
    toastEl.textContent = msg;
    toastEl.hidden = false;
    if (toastTimer) { window.clearTimeout(toastTimer); }
    toastTimer = window.setTimeout(function () { toastEl.hidden = true; }, 2600);
  }

  function renderRail() {
    clear(railEl);

    var brand = el("div", "brand");
    var mark = el("div", "brand-mark");
    mark.appendChild(icon("shield", 18));
    var btext = el("div", "brand-text");
    btext.appendChild(el("div", "brand-name", "SabiRoute"));
    btext.appendChild(el("div", "brand-ver", "CONSOLE · READ-ONLY EXCEPT LIFECYCLE"));
    brand.appendChild(mark);
    brand.appendChild(btext);
    railEl.appendChild(brand);

    var search = el("label", "rail-search");
    search.appendChild(icon("search", 14));
    var input = document.createElement("input");
    input.type = "search";
    input.placeholder = "Search routes";
    input.setAttribute("aria-label", "Search routes");
    input.value = state.filter;
    input.addEventListener("input", function () {
      state.filter = input.value;
      renderStage();
    });
    search.appendChild(input);
    railEl.appendChild(search);

    var groups = ["Console", "Observe"];
    for (var g = 0; g < groups.length; g++) {
      var gname = groups[g];
      var wrap = el("div", "nav-group");
      wrap.appendChild(el("div", "nav-group-label", gname));
      for (var i = 0; i < VIEWS.length; i++) {
        var v = VIEWS[i];
        if (v.group !== gname) { continue; }
        var a = el("a", "nav-item" + (state.view === v.id ? " is-active" : ""));
        a.href = "#" + v.id;
        a.setAttribute("aria-current", state.view === v.id ? "page" : "false");
        var ic = el("span", "ico");
        ic.appendChild(icon(v.icon, 15));
        var tx = el("span", "nav-item-text");
        tx.appendChild(el("span", "nav-item-title", v.title));
        tx.appendChild(el("span", "nav-item-sub", v.sub));
        a.appendChild(ic);
        a.appendChild(tx);
        var count = countFor(v.id);
        if (count !== null) { a.appendChild(el("span", "nav-count", count)); }
        a.addEventListener("click", function (ev) {
          var id = this.getAttribute("href").slice(1);
          ev.preventDefault();
          if (window.location.hash.slice(1) !== id) { window.location.hash = id; }
          else { state.view = id; renderRail(); renderStage(); }
        });
        wrap.appendChild(a);
      }
      railEl.appendChild(wrap);
    }

    var foot = el("div", "rail-foot");
    var m = metricsOf();
    foot.appendChild(railStat("Requests", fmt(pickNum(m, ["requests_total", "requests", "total"]))));
    foot.appendChild(railStat("Failed", fmt(pickNum(m, ["requests_failed", "failed", "failures"]))));
    foot.appendChild(railStat("Deployments", String(deployments().length)));

    var actions = el("div", "rail-actions");
    var refresh = el("button", "btn", "Refresh");
    refresh.type = "button";
    refresh.addEventListener("click", function () { load(); });
    var forget = el("button", "btn is-danger", readKey() ? "Forget key" : "Set key");
    forget.type = "button";
    forget.addEventListener("click", function () {
      if (readKey()) {
        writeKey("");
        toast("Credential cleared");
        load();
      } else {
        var v2 = window.prompt("Admin credential (this tab's sessionStorage only):");
        if (v2 && v2.trim()) {
          writeKey(v2.trim());
          toast("Credential stored for this tab");
          load();
        }
      }
    });
    actions.appendChild(refresh);
    actions.appendChild(forget);

    // Two quiet text buttons, below the live chip, per spec 5.4.
    actions.appendChild(lifecycleButton("restart", state.caps));
    actions.appendChild(lifecycleButton("shutdown", state.caps));

    // The reason is rendered, not just put in a title attribute: a disabled
    // button takes no pointer events, so a tooltip on it is unreachable.
    if (state.caps && state.caps.reason &&
        (state.caps.restart === false || state.caps.shutdown === false)) {
      var why = el("p", "rail-note", state.caps.reason);
      why.id = "lifecycle-why";
      actions.appendChild(why);
    }

    foot.appendChild(actions);
    railEl.appendChild(foot);
  }

  /* One lifecycle button, disabled with a stated reason when the server says
     the action would be refused. `/admin/gateway/capabilities` evaluates all
     three gates and returns `reason` naming the caller's own observed source,
     so a refused operator learns what to add instead of getting a bare 403.

     `caps` is null until the first poll lands, and stays null when that call
     itself failed. In that case the button stays ENABLED and the server
     remains the authority: guessing "disabled" would strand an operator whose
     gate is actually open, which is worse than a 403 they can read. */
  function lifecycleButton(action, caps) {
    var btn = el("button", "btn quiet", action === "restart" ? "Restart" : "Shut down");
    btn.type = "button";
    if (caps && caps[action] === false) {
      btn.disabled = true;
      btn.classList.add("is-gated");
      // Points at the single reason paragraph renderRail appends after both
      // buttons, so either control announces the same explanation.
      btn.setAttribute("aria-describedby", "lifecycle-why");
    } else {
      btn.addEventListener("click", function () { confirmLifecycle(action); });
    }
    return btn;
  }

  function railStat(label, value) {
    var row = el("div", "rail-stat");
    row.appendChild(el("span", null, label));
    row.appendChild(el("b", null, value));
    return row;
  }
  function pickNum(obj, names) {
    if (!obj) { return null; }
    for (var i = 0; i < names.length; i++) {
      if (obj[names[i]] !== undefined) { return obj[names[i]]; }
    }
    return null;
  }

  function countFor(id) {
    if (!state.data) { return null; }
    if (id === "routing") { return String(deployments().length); }
    if (id === "errors") { return String(errorRows().length); }
    if (id === "tokens") { return String(usageRows().length); }
    return null;
  }

  function metricsOf() {
    var d = state.data;
    if (!d || !isObj(d.metrics)) { return null; }
    return d.metrics;
  }
  function deployments() { return state.data ? toRecords(state.data.health) : []; }
  function latencyRows() { return state.data ? toRecords(state.data.latency) : []; }
  function errorRows() { return state.data ? toCountRecords(state.data.errors) : []; }
  function usageRows() { return state.data ? toCountRecords(state.data.usage) : []; }

  function meanLatency() {
    var lat = latencyRows(), sum = 0, seen = 0;
    for (var i = 0; i < lat.length; i++) {
      var a = num(pick(lat[i], ["average_ms", "avg_ms", "mean_ms"]));
      if (a !== null) { sum += a; seen++; }
    }
    if (!seen) { return null; }
    return Math.round((sum / seen) * 10) / 10;
  }

  function renderStage() {
    clear(stageEl);
    stageEl.appendChild(buildTopbar());
    var banner = buildReconnectBanner();
    if (banner) { stageEl.appendChild(banner); }
    stageEl.appendChild(buildVerdict());

    if (state.view === "overview") { renderOverview(); }
    else if (state.view === "routing") { renderRoutes(); }
    else if (state.view === "latency") { renderLatency(); }
    else if (state.view === "errors") { renderErrors(); }
    else { renderTokens(); }

    stageEl.appendChild(buildFoot());
  }

  function buildTopbar() {
    var bar = el("div", "topbar");
    var left = el("div");
    var view = VIEWS.filter(function (v) { return v.id === state.view; })[0] || VIEWS[0];
    left.appendChild(el("h1", "page-title", view.title));
    left.appendChild(el("div", "page-sub", view.sub + " · read-only except the two lifecycle actions"));
    bar.appendChild(left);

    var right = el("div", "topbar-right");
    var live = el("div", "live" + (state.error ? " is-stale" : ""));
    live.appendChild(el("span", "dot"));
    live.appendChild(el("span", null, state.error ? "Poll failing" : "Live · 15s poll"));
    right.appendChild(live);
    if (state.updatedAt) { right.appendChild(el("div", "live", "Updated " + state.updatedAt)); }
    bar.appendChild(right);
    return bar;
  }

  function buildVerdict() {
    var parts = [];
    var tone = "ok";
    var icoName = "shield";

    var deps = deployments();
    if (state.error) {
      parts.push(state.keyRejected ? "Credential rejected" : "Admin endpoint unreachable");
      tone = "bad";
      icoName = "alert";
    } else if (!deps.length) {
      parts.push("No deployments reporting");
      tone = "warn";
      icoName = "alert";
    } else {
      parts.push(deps.length + " deployment" + (deps.length === 1 ? "" : "s") + " reporting");
    }

    var m = metricsOf();
    var failed = num(pickNum(m, ["requests_failed", "failed", "failures"]));
    if (failed !== null) {
      parts.push(failed === 0 ? "no failures since start" : failed + " failures since start");
      if (failed > 0 && tone === "ok") { tone = "warn"; icoName = "alert"; }
    } else {
      parts.push("failure count unknown");
    }

    var mean = meanLatency();
    if (mean !== null) { parts.push("avg " + mean + " ms"); }

    var box = el("div", "verdict" + (tone === "warn" ? " tone-warn" : tone === "bad" ? " tone-bad" : ""));
    var ic = el("span", "verdict-ico");
    ic.appendChild(icon(icoName, 16));
    box.appendChild(ic);

    var line = el("p", "verdict-line");
    for (var p = 0; p < parts.length; p++) {
      if (p > 0) { line.appendChild(el("span", "verdict-sep")); }
      line.appendChild(el("span", "verdict-part", parts[p]));
    }
    box.appendChild(line);
    return box;
  }

  function renderOverview() {
    // Spec section 1 order: hero/triad, quick start beside recent requests,
    // then the map (the map is the summary, the table is the detail).
    stageEl.appendChild(buildStats());
    var two = el("div", "home-row two");
    two.appendChild(buildQuickStart());
    two.appendChild(buildRecentRequests());
    stageEl.appendChild(two);
    stageEl.appendChild(buildTopologyPanel());
    stageEl.appendChild(buildDeployCards());
    stageEl.appendChild(buildTopRoutesPanel());
    var split = el("div", "split");
    split.appendChild(buildErrorsPanel());
    split.appendChild(buildTokensPanel());
    stageEl.appendChild(split);
    stageEl.appendChild(buildPipelineStrip());
  }

  function buildStats() {
    var grid = el("div", "stat-grid");
    var m = metricsOf();

    grid.appendChild(statTile("pulse", "Requests", fmt(pickNum(m, ["requests_total", "requests", "total"])),
      m ? "since process start" : "metrics unavailable", "lime"));
    grid.appendChild(statTile("shield", "Successful", fmt(pickNum(m, ["requests_successful", "successful", "succeeded"])),
      "completed without error", "lime"));
    grid.appendChild(statTile("alert", "Failed", fmt(pickNum(m, ["requests_failed", "failed", "failures"])),
      "classified failures", "bad"));
    grid.appendChild(statTile("clock", "Rate limited", fmt(pickNum(m, ["requests_rate_limited", "rate_limited", "limited"])),
      "rejected by budget policy", "amber"));

    var mean = meanLatency();
    grid.appendChild(statTile("clockup", "Mean latency",
      mean === null ? DASH : mean + " ms",
      mean === null ? "no latency samples" : "across " + latencyRows().length + " models", ""));

    var deps = deployments(), up = 0;
    for (var d = 0; d < deps.length; d++) { if (stateOf(deps[d]).tone === "up") { up++; } }
    grid.appendChild(statTile("server", "Deployments",
      deps.length ? up + "/" + deps.length : "0",
      deps.length ? "reporting up" : "none reporting", deps.length ? "lime" : "amber"));

    return grid;
  }

  function statTile(icoName, label, value, note, tone) {
    var t = el("div", "stat" + (tone ? " is-" + tone : ""));
    var head = el("div", "stat-head");
    var ic = el("span", "stat-ico");
    ic.appendChild(icon(icoName, 13));
    head.appendChild(ic);
    head.appendChild(el("span", "stat-label", label));
    t.appendChild(head);
    t.appendChild(el("div", "stat-value" + (value === DASH ? " is-unknown" : ""), value));
    t.appendChild(el("div", "stat-note", note));
    return t;
  }

  /* ---------- Obsidian provider topology ----------
     Built to console-v4.1-spec.md section 2 as amended by the 2026-11-28
     design review (fixes 1-5):
       - role="group", never role="img": role="img" flattens every tabindex
         child and would make A15 unpassable on its own.
       - state lives on a shape channel first, colour second, so the map
         survives greyscale and red-green colour blindness.
       - motion is gated on the poll delta, never on a windowed total, so
         "stop the traffic, the map goes still" is literally true (A14).
       - select is local and cheap; only the explicit filter control touches
         the table.
       - route names come from /admin/health verbatim. Nothing is invented.
     ---------- */
  var TOPO = { w: 1200, h: 560, cx: 600, cy: 300, rx: 419, ry: 240 };
  var TOPO_NARROW = "(max-width: 900px)";

  function spokePoint(i, count) {
    var ang = (i * (360 / count) - 90) * Math.PI / 180;
    return { x: TOPO.cx + TOPO.rx * Math.cos(ang), y: TOPO.cy + TOPO.ry * Math.sin(ang) };
  }

  // Two letters from the PROVIDER word, not the namespace prefix. Using the
  // first two words made every sabiroute-* route read "S" + first letter, so
  // cerebras, cloudflare and cohere all rendered "SC", openai and openrouter
  // both "SO", gemini and groq both "SG" - nine distinct glyphs for fourteen
  // routes, which is why the topology looked like five unnamed providers.
  // Taking the provider word's first two letters gives 14 unique glyphs.
  function glyphOf(name) {
    var parts = String(name).split(/[^A-Za-z0-9]+/), words = [];
    for (var i = 0; i < parts.length; i++) { if (parts[i]) { words.push(parts[i]); } }
    if (!words.length) { return "?"; }
    var provider = words[words.length - 1];
    // openai and openrouter both abbreviate to "OP". Strip a leading "open"
    // first so they become AI and RO. This is the only collision left after
    // taking the provider word rather than the namespace prefix.
    if (/^open/i.test(provider) && provider.length > 5) {
      provider = provider.slice(4);
    }
    if (provider.length >= 2) { return provider.slice(0, 2).toUpperCase(); }
    if (words.length >= 2) { return (words[0].charAt(0) + provider.charAt(0)).toUpperCase(); }
    return provider.toUpperCase();
  }

  // The route name as a reader says it, without the namespace prefix.
  function routeLabel(name) {
    return String(name).replace(/^sabiroute-/, "");
  }

  function toneClass(tone) {
    if (tone === "up") { return "up"; }
    if (tone === "warn") { return "held"; }
    if (tone === "bad") { return "down"; }
    return "unknown";
  }
  function stateWord(cls) {
    if (cls === "up") { return "up"; }
    if (cls === "held") { return "held in cooldown"; }
    if (cls === "down") { return "down"; }
    return "unknown";
  }

  function svgEl(tag, attrs) {
    var n = document.createElementNS(SVGNS, tag);
    if (attrs) {
      for (var k in attrs) {
        if (Object.prototype.hasOwnProperty.call(attrs, k)) { n.setAttribute(k, String(attrs[k])); }
      }
    }
    return n;
  }

  function swatch(kind, label) {
    var s = el("span");
    s.appendChild(el("i", "sw " + kind));
    s.appendChild(el("span", null, label));
    return s;
  }

  function avgOf(rec) { return num(pick(rec, ["average_ms", "avg_ms", "mean_ms"])); }
  function lastOf(rec) { return num(pick(rec, ["last_ms", "last", "latest_ms"])); }
  function okOf(rec) { return num(pick(rec, ["total_successes", "successes"])); }
  function failOf(rec) { return num(pick(rec, ["total_failures", "failures"])); }

  function topoAriaLabel(name, rec, cls) {
    var bits = [name, stateWord(cls)];
    var avg = avgOf(rec);
    bits.push(avg === null ? "no latency sample" : Math.round(avg) + " milliseconds average");
    var s = holdSeconds(rec);
    if (num(s) !== null) { bits.push(Math.round(num(s)) + " seconds cooldown remaining"); }
    return bits.join(", ");
  }

  /* ---------- routes shared by the map, the table and the chips ---------- */
  function mergedRoutes() {
    var deps = deployments(), lat = latencyRows(), byRoute = {};
    for (var i = 0; i < lat.length; i++) {
      var name = pick(lat[i], ["route", "model", "model_name", "name", "key"]);
      if (name) { byRoute[String(name)] = lat[i]; }
    }
    var out = [];
    for (var d = 0; d < deps.length; d++) {
      var rec = deps[d];
      var rn = String(pick(rec, ["route", "model", "model_name", "name", "key"]) || DASH);
      var merged = {}, k, l = byRoute[rn];
      if (l) { for (k in l) { if (Object.prototype.hasOwnProperty.call(l, k)) { merged[k] = l[k]; } } }
      for (k in rec) { if (Object.prototype.hasOwnProperty.call(rec, k)) { merged[k] = rec[k]; } }
      merged.route = rn;
      out.push(merged);
    }
    if (!out.length && lat.length) {
      for (var j = 0; j < lat.length; j++) { out.push(lat[j]); }
    }
    out.sort(function (a, b) {
      return String(a.route).localeCompare(String(b.route));
    });
    return out;
  }

  function routeRecords() {
    var out = mergedRoutes();
    var q = state.filter.trim().toLowerCase();
    if (q) {
      out = out.filter(function (r) { return String(r.route).toLowerCase().indexOf(q) !== -1; });
    }
    return out;
  }

  /* ---------- topology panel ---------- */
  function buildTopologyPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Provider topology"));

    var routes = mergedRoutes(), up = 0;
    for (var i = 0; i < routes.length; i++) { if (stateOf(routes[i]).tone === "up") { up++; } }
    left.appendChild(el("div", "panel-sub", routes.length
      ? up + " up · " + (routes.length - up) + " not up · names read from /admin/health"
      : "No deployments reporting. The hub is shown alone."));
    head.appendChild(left);

    var side = el("div", "panel-head-side");
    var lg = el("div", "topo-legend");
    lg.appendChild(swatch("up", "up"));
    lg.appendChild(swatch("held", "held"));
    lg.appendChild(swatch("down", "down"));
    lg.appendChild(swatch("unknown", "unknown"));
    side.appendChild(lg);
    head.appendChild(side);
    panel.appendChild(head);

    var body = el("div", "panel-body flush");
    var wrap = el("div", "topo-wrap");
    var narrow = window.matchMedia(TOPO_NARROW).matches;
    wrap.appendChild(narrow ? buildTopoSpine(routes) : buildTopoSvg(routes));
    body.appendChild(wrap);
    body.appendChild(buildTopoStrip(routes));
    panel.appendChild(body);
    return panel;
  }

  function buildTopoSvg(routes) {
    var svg = svgEl("svg", {
      viewBox: "0 0 " + TOPO.w + " " + TOPO.h,
      preserveAspectRatio: "xMidYMid meet",
      "class": "topo-svg",
      role: "group",
      "aria-label": "Provider topology: " + routes.length +
        " routes around the SabiRoute hub. Press Tab to move between routes."
    });

    var count = routes.length;
    var gSpokes = svgEl("g"), gRate = svgEl("g");
    var gAmbient = svgEl("g"), gPulse = svgEl("g"), gNodes = svgEl("g");

    travelUsed = 0;  // one render, one budget, so a burst cannot exceed the cap
    for (var i = 0; i < count; i++) {
      var rec = routes[i], name = String(rec.route);
      var cls = toneClass(stateOf(rec).tone);
      var p = spokePoint(i, count);
      var d = "M" + TOPO.cx + " " + TOPO.cy + " L" + p.x.toFixed(1) + " " + p.y.toFixed(1);

      // Persistence: while the last poll saw a delta, the spoke keeps a faint
      // glow until the next poll replaces it. A 0.5s event followed by 14.5s
      // of stillness is what reads as a dead map.
      var glowed = typeof state.okNow[name] === "number" && state.okNow[name] > 0;
      var line = svgEl("path", {
        id: "spoke-" + i,
        "class": "spoke " + cls + (glowed ? " spoke-glow" : ""),
        d: d
      });
      gSpokes.appendChild(line);
      gRate.appendChild(rateTick(p, rec, cls));
      gAmbient.appendChild(ambientPulse(p, cls, i));
      gPulse.appendChild(pollPulse(p, d, name, cls));
      gNodes.appendChild(buildTopoNode(rec, name, cls, p, line));
    }

    var hub = svgEl("g", {
      "class": "hub-hit",
      role: "button",
      tabindex: "0",
      "aria-label": "SabiRoute hub. Clear the selected route."
    });
    hub.appendChild(svgEl("circle", { "class": "hub-ring o", cx: TOPO.cx, cy: TOPO.cy, r: 74 }));
    hub.appendChild(svgEl("circle", { "class": "hub-core", cx: TOPO.cx, cy: TOPO.cy, r: 54 }));
    var hubRing = svgEl("circle", { "class": "hub-ring", cx: TOPO.cx, cy: TOPO.cy, r: 54 });
    hub.appendChild(hubRing);
    // Hub breath: scales with the aggregate delta of this poll, bounded to
    // 0.4-0.8s, fires once and freezes. Causal, so it must stop with traffic.
    var agg = 0;
    for (var ak in state.okNow) {
      if (typeof state.okNow[ak] === "number") { agg += state.okNow[ak]; }
    }
    if (agg > 0) {
      hubRing.appendChild(svgEl("animate", {
        attributeName: "opacity",
        values: "0.2;0.7;0.2",
        dur: (0.4 + Math.min(agg, 40) / 100).toFixed(2) + "s",
        fill: "freeze"
      }));
    }
    var ht = svgEl("text", { "class": "hub-t", x: TOPO.cx, y: TOPO.cy - 3 });
    ht.textContent = "SABIROUTE";
    var hs = svgEl("text", { "class": "hub-s", x: TOPO.cx, y: TOPO.cy + 12 });
    hs.textContent = count + " routes";
    hub.appendChild(ht);
    hub.appendChild(hs);
    hub.addEventListener("click", function () { selectTopo(""); });
    hub.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectTopo(""); }
    });

    svg.appendChild(gSpokes);
    svg.appendChild(gAmbient);
    svg.appendChild(gRate);
    svg.appendChild(gPulse);
    svg.appendChild(gNodes);
    svg.appendChild(hub);
    return svg;
  }

  /* Narrow screens get a vertical spine at fixed pixel sizes. The same state
     language and the same selection behaviour, so it stays one component. */
  function buildTopoSpine(routes) {
    var svg = svgEl("svg", {
      viewBox: "0 0 360 " + (80 + routes.length * 44 + 16),
      preserveAspectRatio: "xMinYMin meet",
      "class": "topo-svg topo-spine",
      role: "group",
      "aria-label": "Provider topology as a vertical spine: " + routes.length +
        " routes below the SabiRoute hub."
    });
    var rail = svgEl("path", {
      "class": "spine-rail",
      d: "M40 80 L40 " + (72 + routes.length * 44)
    });
    svg.appendChild(rail);

    svg.appendChild(svgEl("circle", { "class": "hub-core", cx: 40, cy: 40, r: 26 }));
    var t = svgEl("text", { "class": "hub-s", x: 40, y: 43 });
    t.textContent = "SR";
    svg.appendChild(t);

    for (var i = 0; i < routes.length; i++) {
      var rec = routes[i], name = String(rec.route);
      var cls = toneClass(stateOf(rec).tone);
      var y = 80 + i * 44;
      var g = svgEl("g", {
        "class": "spine-row node " + cls + (state.sel === name ? " sel" : ""),
        role: "button",
        tabindex: "0",
        "aria-label": topoAriaLabel(name, rec, cls)
      });
      g.appendChild(svgEl("rect", { x: 22, y: y - 17, width: 34, height: 34, rx: 9 }));
      var gl = svgEl("text", { x: 39, y: y + 3.5 });
      gl.textContent = glyphOf(name);
      g.appendChild(gl);
      g.appendChild(stateMark(72, y, cls));
      var nm = svgEl("text", { "class": "spine-name", x: 84, y: y + 3.5 });
      nm.textContent = name;
      g.appendChild(nm);
      attachTopoInput(g, name, null);
      svg.appendChild(g);
    }
    return svg;
  }

  function rateTick(p, rec, cls) {
    /* Rate as a static, honest mark: a tick whose length steps by order of
       magnitude of observed successes. It never moves, so it can never be
       mistaken for activity, and it survives grayscale and reduced motion. */
    var ok = okOf(rec);
    if (ok === null || ok <= 0) { return svgEl("g"); }
    var len = ok >= 100 ? 4 : ok >= 10 ? 3 : 2;
    var t = 0.62;
    var x = TOPO.cx + (p.x - TOPO.cx) * t;
    var y = TOPO.cy + (p.y - TOPO.cy) * t;
    var dx = p.x - TOPO.cx, dy = p.y - TOPO.cy;
    var m = Math.sqrt(dx * dx + dy * dy) || 1;
    var nx = -dy / m * len, ny = dx / m * len;
    return svgEl("line", {
      "class": "rate " + cls,
      x1: (x - nx).toFixed(1), y1: (y - ny).toFixed(1),
      x2: (x + nx).toFixed(1), y2: (y + ny).toFixed(1)
    });
  }

  var TRAVEL_PER_ROUTE = 3, TRAVEL_TOTAL = 12, travelUsed = 0;

  // RR-8/RR-9: a background tab must do no work. CSS animation is paused via
  // the is-hidden class on <html>; spawns are refused outright below, so no
  // element is created that would then need pausing.
  document.addEventListener("visibilitychange", function () {
    document.documentElement.classList.toggle("is-hidden", document.hidden === true);
  });

  function pollPulse(p, d, name, cls) {
    /* A dash travelling provider -> hub, one per observed success, capped so a
       burst cannot strobe. Direction is the meaning: a request completed since
       the last poll, not a flash at a fixed radius. The dash is drawn on a
       reversed path (provider -> hub) so 100 -> 0 always reads as travel
       inward, whatever order the spoke itself was built in. */
    var delta = state.okNow[name];
    if (document.hidden === true) { return svgEl("g"); }  // hidden tab: no spawns
    /* Reduced motion: same rule as ambientPulse below - SMIL ignores CSS, so the
       element must never be created rather than hidden. Relying on a CSS
       display:none belt would leave a running <animate> on an invisible path,
       and would make the behaviour unprovable without media emulation. */
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return svgEl("g");
    }
    if (typeof delta !== "number" || delta <= 0 || cls !== "up") { return svgEl("g"); }
    var g = svgEl("g", { "class": "travel" });
    var inward = "M" + p.x.toFixed(1) + " " + p.y.toFixed(1) + " L" + TOPO.cx + " " + TOPO.cy;
    var want = Math.min(delta, TRAVEL_PER_ROUTE);
    for (var i = 0; i < want && travelUsed < TRAVEL_TOTAL; i++) {
      travelUsed += 1;
      var seg = svgEl("path", {
        "class": "pulse pulse-travel",
        d: inward,
        pathLength: "100",
        "stroke-dasharray": "10 90",
        "stroke-dashoffset": "100"
      });
      seg.appendChild(svgEl("animate", {
        attributeName: "stroke-dashoffset", from: "100", to: "0",
        dur: "0.5s", begin: (i * 0.08).toFixed(2) + "s", fill: "freeze"
      }));
      g.appendChild(seg);
    }
    return g;
  }

  function ambientPulse(p, cls, idx) {
    /* Ambient layer: one slow dash that keeps travelling while the route is
       healthy, so the map never sits motionless between polls. It encodes
       HEALTH, not traffic. It is a separate class (.pulse-ambient) from the
       traffic dash (.pulse-travel), so stopping a route's traffic still
       empties the traffic layer and A14 keeps passing on its own selector.
       Suppressed entirely under reduced motion: SMIL cannot be paused by CSS,
       so the element must never be created rather than hidden. */
    if (document.hidden === true) { return svgEl("g"); }
    if (cls !== "up") { return svgEl("g"); }
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return svgEl("g");
    }
    var g = svgEl("g", { "class": "travel-ambient" });
    var inward = "M" + p.x.toFixed(1) + " " + p.y.toFixed(1) + " L" + TOPO.cx + " " + TOPO.cy;
    var seg = svgEl("path", {
      "class": "pulse pulse-ambient",
      d: inward,
      pathLength: "100",
      "stroke-dasharray": "9 91",
      "stroke-dashoffset": "100"
    });
    seg.appendChild(svgEl("animate", {
      attributeName: "stroke-dashoffset", from: "100", to: "0",
      dur: "3.2s", repeatCount: "indefinite",
      // Stagger by node index so fourteen dashes never march in lockstep.
      begin: (idx * 0.23).toFixed(2) + "s", fill: "freeze"
    }));
    g.appendChild(seg);
    return g;
  }

  function stateMark(cx, cy, cls) {
    /* The primary state channel. Four shapes, distinguishable at 21px and in
       greyscale: filled circle (up), quarter ring (held), bar (down),
       hollow circle (unknown). */
    var g = svgEl("g", { "class": "mark " + cls, transform: "translate(" + cx + " " + cy + ")" });
    if (cls === "up") {
      g.appendChild(svgEl("circle", { r: 3.4, "class": "mk-fill" }));
    } else if (cls === "unknown") {
      g.appendChild(svgEl("circle", { r: 3.4, "class": "mk-hollow" }));
    } else if (cls === "held") {
      g.appendChild(svgEl("path", { "class": "mk-arc", d: "M0 -5 A5 5 0 0 1 5 0" }));
      g.appendChild(svgEl("path", { "class": "mk-arc", d: "M0 5 A5 5 0 0 1 -5 0" }));
    } else {
      g.appendChild(svgEl("path", { "class": "mk-bar", d: "M-4 -4 L4 4" }));
      g.appendChild(svgEl("path", { "class": "mk-bar", d: "M4 -4 L-4 4" }));
    }
    return g;
  }

  function buildTopoNode(rec, name, cls, p, line) {
    var selected = state.sel === name;
    var g = svgEl("g", {
      "class": "node " + cls + (selected ? " sel" : ""),
      tabindex: "0",
      role: "button",
      "aria-label": topoAriaLabel(name, rec, cls)
    });
    // Perspective cue: the lower half reads nearer. The node is never
    // larger than the hub.
    g.style.setProperty("--ns", p.y < TOPO.cy ? "0.94" : "1");

    g.appendChild(svgEl("rect", {
      x: (p.x - 22).toFixed(1), y: (p.y - 22).toFixed(1),
      width: 44, height: 44, rx: 12
    }));

    var glyph = svgEl("text", { x: p.x.toFixed(1), y: (p.y + 3.5).toFixed(1) });
    glyph.textContent = glyphOf(name);
    g.appendChild(glyph);

    // Every route carries its name, not just the two-letter glyph. Placed
    // radially outside the node so it never sits under the shape, and
    // anchored by side so the left and right arcs read outward, not across
    // the hub. Previously the name existed only in the hover tooltip and the
    // aria-label, so an unnamed map was the default view.
    var _ldx = p.x - TOPO.cx, _ldy = p.y - TOPO.cy;
    var _llen = Math.sqrt(_ldx * _ldx + _ldy * _ldy) || 1;
    var _lx = p.x + (_ldx / _llen) * 38;
    var _ly = p.y + (_ldy / _llen) * 26;
    var _anchor = _lx < TOPO.cx - 70 ? "end"
      : (Math.abs(_lx - TOPO.cx) < 70 ? "middle" : "start");
    var label = svgEl("text", {
      "class": "node-label",
      x: _lx.toFixed(1),
      y: (_ly + 3).toFixed(1)
    });
    label.textContent = routeLabel(name);
    // Anchor through the CSSOM, not a style attribute. A style attribute set
    // with setAttribute on this SVG text did not parse into CSSOM here, so
    // the declaration was silently ignored and .node text's text-anchor:
    // middle centred every label on its own node — the left and right arcs
    // read inward instead of outward. Assigning the property applies.
    // Statics live in the .node .node-label rule in the stylesheet.
    label.style.textAnchor = _anchor;
    g.appendChild(label);

    g.appendChild(stateMark(p.x + 15, p.y - 15, cls));

    var secs = holdSeconds(rec);
    if (cls === "held" && num(secs) !== null) {
      var n = Math.max(0, Math.round(num(secs)));
      var r = 26, c = 2 * Math.PI * r;
      var arc = svgEl("circle", {
        "class": "arc", cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: r,
        "stroke-dasharray": c.toFixed(1), "stroke-dashoffset": "0",
        transform: "rotate(-90 " + p.x.toFixed(1) + " " + p.y.toFixed(1) + ")"
      });
      arc.appendChild(svgEl("animate", {
        attributeName: "stroke-dashoffset", from: "0", to: c.toFixed(1),
        dur: "1s", repeatCount: "indefinite", calcMode: "linear"
      }));
      g.appendChild(arc);
      var rem = svgEl("text", { "class": "arc-num", x: p.x.toFixed(1), y: (p.y + 40).toFixed(1) });
      rem.textContent = n + "s";
      g.appendChild(rem);
    }

    if (selected) {
      var cap = svgEl("text", {
        "class": "pin-cap", x: p.x.toFixed(1),
        y: (p.y + (p.y > TOPO.cy ? 54 : -30)).toFixed(1)
      });
      cap.textContent = "SELECTED";
      g.appendChild(cap);
    }

    attachTopoInput(g, name, line);
    return g;
  }

  function attachTopoInput(g, name, line) {
    function hot(on) {
      if (line) {
        if (on) { line.classList.add("hot"); } else { line.classList.remove("hot"); }
      }
      if (!state.sel) {
        state.hover = on ? name : "";
        renderTopoStrip();
      }
    }
    g.addEventListener("mouseenter", function () { hot(true); });
    g.addEventListener("mouseleave", function () { hot(false); });
    g.addEventListener("focus", function () { hot(true); });
    g.addEventListener("blur", function () { hot(false); });
    g.addEventListener("click", function () { selectTopo(state.sel === name ? "" : name); });
    g.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " " || e.key === "Spacebar") {
        e.preventDefault();
        selectTopo(state.sel === name ? "" : name);
        // The rebuild above destroys this element, so put focus back on the
        // node for the same route or the keyboard user is stranded.
        refocusTopoNode(name);
      }
    });
  }

  /* ---------- the fixed strip: one surface for hover, focus and selection ---------- */
  function buildTopoStrip(routes) {
    var strip = el("div", "topo-strip");
    strip.id = "topo-strip";
    strip.setAttribute("aria-live", "polite");
    renderIntoStrip(strip, routes);
    return strip;
  }

  function renderTopoStrip() {
    var strip = document.getElementById("topo-strip");
    if (strip) { renderIntoStrip(strip, mergedRoutes()); }
  }

  function renderIntoStrip(strip, routes) {
    clear(strip);
    var name = state.sel || state.hover;
    var rec = null;
    for (var i = 0; i < routes.length; i++) {
      if (String(routes[i].route) === name) { rec = routes[i]; break; }
    }

    if (!name || !rec) {
      strip.appendChild(el("div", "ts-idle",
        routes.length
          ? "Focus or select a route to read its detail here."
          : "No deployments are reporting."));
      return;
    }

    var cls = toneClass(stateOf(rec).tone);
    var row = el("div", "ts-row");

    var main = el("div", "ts-main");
    var nm = el("div", "ts-name");
    nm.appendChild(el("span", null, name));
    nm.appendChild(el("span", "ts-state " + cls, stateWord(cls)));
    main.appendChild(nm);

    var facts = [];
    var avg = avgOf(rec), last = lastOf(rec), ok = okOf(rec), fail = failOf(rec);
    var secs = holdSeconds(rec);
    facts.push("avg " + (avg === null ? DASH : Math.round(avg) + " ms"));
    facts.push("last " + (last === null ? DASH : Math.round(last) + " ms"));
    facts.push("ok " + (ok === null ? DASH : ok));
    facts.push("fail " + (fail === null ? DASH : fail));
    if (num(secs) !== null) { facts.push("cooldown " + Math.round(num(secs)) + "s"); }
    main.appendChild(el("div", "ts-facts", facts.join("  ·  ")));
    row.appendChild(main);

    var actions = el("div", "ts-actions");
    if (state.filter === name) {
      var clearBtn = el("button", "ts-btn", "Clear filter");
      clearBtn.type = "button";
      clearBtn.addEventListener("click", function () { applyFilter(""); });
      actions.appendChild(clearBtn);
    } else {
      var filt = el("button", "ts-btn", "Show only this route in the table");
      filt.type = "button";
      filt.addEventListener("click", function () { applyFilter(name); });
      actions.appendChild(filt);
    }
    var sel = el("button", "ts-btn ghost", "Deselect");
    sel.type = "button";
    sel.addEventListener("click", function () { selectTopo(""); });
    actions.appendChild(sel);
    row.appendChild(actions);
    strip.appendChild(row);
  }

  function selectTopo(name) {
    state.sel = name || "";
    state.hover = "";
    renderStage();
  }

  /* selectTopo -> renderStage rebuilds the whole topology SVG, so the <g> that
     was focused is destroyed and the browser drops focus to <body>. A keyboard
     user who pressed Enter lost their place and had to Tab in from the top of
     the page again (found by the A15 check). Re-focus the rebuilt node for the
     same route, by the label it renders rather than by index, so the pin and
     the focus land on the same provider after the rebuild. */
  function refocusTopoNode(name) {
    var svg = document.querySelector(".topo-svg");
    if (!svg) { return; }
    var want = routeLabel(name);
    var nodes = svg.querySelectorAll("g.node");
    for (var i = 0; i < nodes.length; i++) {
      var lbl = nodes[i].querySelector(".node-label");
      if (lbl && lbl.textContent === want) { nodes[i].focus(); return; }
    }
  }
  function applyFilter(name) {
    state.filter = name || "";
    renderStage();
  }

  function buildTopRoutesPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Routes"));
    left.appendChild(el("div", "panel-sub",
      "One row per deployment. Unknown values render as an em dash, never as zero."));
    head.appendChild(left);
    var a = el("a", "btn", "Open table");
    a.href = "#routing";
    head.appendChild(a);
    panel.appendChild(head);
    panel.appendChild(routeTable(routeRecords().slice(0, 8)));
    return panel;
  }

  function holdSeconds(rec) {
    var direct = pick(rec, ["hold", "cooldown_s", "hold_s", "cooldown"]);
    if (num(direct) !== null) { return direct; }
    var until = pick(rec, ["cooldown_until", "hold_until"]);
    if (!until) { return null; }
    var ts = Date.parse(until);
    if (isNaN(ts) || ts <= Date.now()) { return null; }
    return Math.round((ts - Date.now()) / 1000);
  }

  function routeTable(rows) {
    var wrap = el("div", "table-wrap");
    if (!rows.length) {
      var e = el("div", "empty");
      if (state.filter.trim()) {
        e.appendChild(el("b", null, "No route matches"));
        e.appendChild(el("div", "empty-sub", "No deployment matches this filter."));
      } else {
        e.appendChild(el("b", null, "No deployments reporting"));
        e.appendChild(el("div", "empty-sub",
          "The console cannot read gateway configuration. Rows appear when /admin/health reports a deployment."));
      }
      wrap.appendChild(e);
      return wrap;
    }

    var t = el("table", "data");
    var thead = el("thead");
    var htr = el("tr");
    for (var c = 0; c < COLUMNS.length; c++) {
      htr.appendChild(el("th", COLUMNS[c].cls || null, COLUMNS[c].label));
    }
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], st = stateOf(r), tr = el("tr");
      tr.appendChild(el("td", "route", String(r.route || DASH)));

      var tdState = document.createElement("td");
      var badge = el("span", "badge " + st.tone);
      badge.appendChild(el("span", "bd"));
      badge.appendChild(el("span", null, st.label));
      tdState.appendChild(badge);
      tr.appendChild(tdState);

      tr.appendChild(numCell(pick(r, ["ok", "successes", "success", "requests_successful", "total_successes"])));
      tr.appendChild(numCell(pick(r, ["fail", "failures", "failed", "requests_failed", "total_failures"])));
      tr.appendChild(numCell(pick(r, ["rel", "rate_limited", "requests_rate_limited"])));
      tr.appendChild(numCell(pick(r, ["average_ms", "avg_ms", "mean_ms"])));
      tr.appendChild(numCell(pick(r, ["last_ms", "last_latency_ms", "latest_ms"])));
      tr.appendChild(numCell(holdSeconds(r)));

      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    wrap.appendChild(t);
    return wrap;
  }

  function numCell(v) {
    var n = num(v);
    var td = el("td", "num" + (n === null ? " unknown" : null));
    td.textContent = n === null ? DASH : (Math.round(n * 10) / 10).toString();
    return td;
  }

  function renderRoutes() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Deployments"));
    left.appendChild(el("div", "panel-sub", "Sorted by severity: down, held, unknown, up."));
    head.appendChild(left);
    panel.appendChild(head);

    var rows = routeRecords(), order = { bad: 0, warn: 1, unknown: 2, up: 3 };
    rows.sort(function (a, b) {
      var oa = order[stateOf(a).tone], ob = order[stateOf(b).tone];
      if (oa !== ob) { return oa - ob; }
      return String(a.route).localeCompare(String(b.route));
    });
    panel.appendChild(routeTable(rows));
    stageEl.appendChild(panel);
  }

  function renderLatency() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Latency"));
    left.appendChild(el("div", "panel-sub", "Per-model averages, slowest first."));
    head.appendChild(left);
    panel.appendChild(head);

    var rows = routeRecords();
    rows.sort(function (a, b) {
      var av = num(pick(a, ["average_ms", "avg_ms", "mean_ms"]));
      var bv = num(pick(b, ["average_ms", "avg_ms", "mean_ms"]));
      if (av === null && bv === null) { return 0; }
      if (av === null) { return 1; }
      if (bv === null) { return -1; }
      return bv - av;
    });
    panel.appendChild(routeTable(rows));
    stageEl.appendChild(panel);
  }

  function renderErrors() { stageEl.appendChild(buildErrorsPanel()); }
  function renderTokens() { stageEl.appendChild(buildTokensPanel()); }

  function buildErrorsPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Errors"));
    left.appendChild(el("div", "panel-sub", "Every failure is classified. No unlabelled errors."));
    head.appendChild(left);
    panel.appendChild(head);

    var rows = errorRows();
    if (!rows.length) {
      var e = el("div", "empty");
      e.appendChild(el("b", null, "No classified failures"));
      e.appendChild(el("div", "empty-sub",
        "Classes appear when a request fails. An empty list is not the same as zero failures."));
      panel.appendChild(e);
      return panel;
    }

    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    htr.appendChild(el("th", null, "Category"));
    htr.appendChild(el("th", "num", "Count"));
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var tr = el("tr");
      tr.appendChild(el("td", "route", String(pick(rows[i], ["category", "class", "type", "route", "key"]) || DASH)));
      tr.appendChild(numCell(pick(rows[i], ["count", "total", "value"])));
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    var wrap = el("div", "table-wrap");
    wrap.appendChild(t);
    panel.appendChild(wrap);
    return panel;
  }

  function buildTokensPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Tokens by model"));
    left.appendChild(el("div", "panel-sub", "Prompt plus completion, cumulative since process start."));
    head.appendChild(left);
    panel.appendChild(head);

    var rows = usageRows();
    if (!rows.length) {
      var e = el("div", "empty");
      e.appendChild(el("b", null, "No usage recorded"));
      e.appendChild(el("div", "empty-sub", "Token counts appear after the first completed request."));
      panel.appendChild(e);
      return panel;
    }

    var t = el("table", "data"), thead = el("thead"), htr = el("tr");
    htr.appendChild(el("th", null, "Model"));
    htr.appendChild(el("th", "num", "Prompt"));
    htr.appendChild(el("th", "num", "Completion"));
    htr.appendChild(el("th", "num", "Total"));
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], tr = el("tr");
      tr.appendChild(el("td", "route", String(pick(r, ["model", "route", "model_name", "name", "key"]) || DASH)));
      tr.appendChild(numCell(pick(r, ["prompt_tokens", "prompt", "input_tokens"])));
      tr.appendChild(numCell(pick(r, ["completion_tokens", "completion", "output_tokens"])));
      tr.appendChild(numCell(pick(r, ["total_tokens", "total", "tokens"])));
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    var wrap = el("div", "table-wrap");
    wrap.appendChild(t);
    panel.appendChild(wrap);
    return panel;
  }

  /* ---------- quick start (spec 3) ---------- */
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      try {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        var okay = document.execCommand("copy");
        document.body.removeChild(ta);
        if (okay) { resolve(); } else { reject(new Error("copy rejected")); }
      } catch (e) { reject(e); }
    });
  }

  function copyButton(text, label) {
    var b = el("button", "copy", label);
    b.type = "button";
    b.addEventListener("click", function () {
      copyText(text).then(function () {
        b.textContent = "Copied";
        b.setAttribute("data-done", "1");
        window.setTimeout(function () {
          b.textContent = label;
          b.setAttribute("data-done", "0");
        }, 1400);
      }, function () {
        toast("Copy failed - select the text instead");
      });
    });
    return b;
  }

  function snippetNode(origin) {
    var frag = document.createDocumentFragment();
    function seg(text, cls) {
      if (cls) { frag.appendChild(el("span", cls, text)); }
      else { frag.appendChild(document.createTextNode(text)); }
    }
    var body = JSON.stringify({
      model: state.qsModel,
      messages: [{ role: "user", content: "hello" }]
    });
    seg("# one request, one decision\n", "c");
    seg("curl", "k");
    seg(" -s " + origin + "/v1/chat/completions \\\n", "s");
    seg("  -H", "k");
    seg(' "Authorization: Bearer $SABIROUTE_API_KEY" \\\n', "s");
    seg("  -H", "k");
    seg(' "Content-Type: application/json" \\\n', "s");
    seg("  -d", "k");
    seg(" '" + body + "'\n", "s");
    return frag;
  }

  function buildQuickStart() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Quick start"));
    left.appendChild(el("div", "panel-sub", "A first request, in under a minute."));
    head.appendChild(left);
    panel.appendChild(head);

    var origin = window.location.origin;
    var urlRow = el("div", "qs-url");
    urlRow.appendChild(el("code", null, origin));
    urlRow.appendChild(copyButton(origin, "Copy"));
    panel.appendChild(urlRow);

    var routes = mergedRoutes();
    var names = [];
    for (var i = 0; i < routes.length; i++) { names.push(String(routes[i].route)); }
    if (!state.qsModel || names.indexOf(state.qsModel) === -1) {
      state.qsModel = names.length ? names[0] : "model-alias";
    }

    var pre = el("pre", "qs-snippet");
    pre.appendChild(snippetNode(origin));
    panel.appendChild(pre);
    var copyRow = el("div", "qs-copy-row");
    copyRow.appendChild(copyButton(
      "curl -s " + origin + "/v1/chat/completions -H \"Authorization: Bearer $SABIROUTE_API_KEY\" " +
        "-H \"Content-Type: application/json\" -d '" +
        JSON.stringify({ model: state.qsModel, messages: [{ role: "user", content: "hello" }] }) + "'",
      "Copy curl"
    ));
    panel.appendChild(copyRow);

    var aliases = el("div", "qs-aliases");
    var shown = names.slice(0, 10);
    for (var j = 0; j < shown.length; j++) {
      (function (nm) {
        var chip = el("button", "alias", nm);
        chip.type = "button";
        chip.setAttribute("aria-pressed", state.qsModel === nm ? "true" : "false");
        chip.addEventListener("click", function () {
          state.qsModel = nm;
          renderStage();
        });
        aliases.appendChild(chip);
      })(shown[j]);
    }
    if (!shown.length) {
      aliases.appendChild(el("span", "qs-why",
        "Aliases appear here when /admin/health reports a deployment."));
    }
    panel.appendChild(aliases);
    panel.appendChild(buildPrereqs(routes));
    return panel;
  }

  /* Prerequisite checks carry real state. Unknown is a legitimate outcome and
     is rendered as its own mark, never as a failure. */
  function buildPrereqs(routes) {
    var box = el("div", "qs-checks");
    var checks = [keyStoreCheck(), litellmCheck(routes), adminCheck()];
    for (var i = 0; i < checks.length; i++) {
      var c = checks[i];
      var row = el("div", "qs-check " + c.state);
      row.appendChild(el("span", "qs-dot",
        c.state === "pass" ? "✓" : c.state === "fail" ? "✗" : "?"));
      var body = el("div");
      body.appendChild(el("span", null, c.label));
      body.appendChild(el("span", "qs-why", c.why));
      row.appendChild(body);
      box.appendChild(row);
    }
    return box;
  }

  function keyStoreCheck() {
    var label = "Key store configured";
    if (state.keyRejected) {
      return { label: label, state: "unknown",
        why: "The admin credential was rejected, so nothing could be measured." };
    }
    if (!state.data) {
      return { label: label, state: "unknown",
        why: "Not measured yet: no poll has completed." };
    }
    if (state.data.metrics) {
      return { label: label, state: "pass",
        why: "/admin/metrics answered, which needs a working key store." };
    }
    return { label: label, state: "fail",
      why: "/admin/metrics did not answer, so request accounting is unavailable." };
  }

  function litellmCheck(routes) {
    var label = "LiteLLM reachable";
    if (state.keyRejected) {
      return { label: label, state: "unknown",
        why: "The admin credential was rejected, so nothing could be measured." };
    }
    if (!state.data || !state.data.health) {
      return { label: label, state: "unknown",
        why: "No health payload has arrived yet." };
    }
    if (!routes.length) {
      return { label: label, state: "unknown",
        why: "No deployment is reporting, so reachability is not observable." };
    }
    var served = 0, known = 0;
    for (var i = 0; i < routes.length; i++) {
      var ok = okOf(routes[i]);
      if (ok !== null) { known++; if (ok > 0) { served++; } }
    }
    if (!known) {
      return { label: label, state: "unknown",
        why: "Health is reporting, but no success counter is readable." };
    }
    if (served) {
      return { label: label, state: "pass",
        why: served + " of " + routes.length + " routes have served at least one request." };
    }
    return { label: label, state: "fail",
      why: "No route has completed a request since process start." };
  }

  function adminCheck() {
    var label = "Admin key accepted";
    if (state.keyRejected) {
      return { label: label, state: "fail",
        why: "A request returned 401 or 403; the stored credential was cleared." };
    }
    if (!state.data) {
      return { label: label, state: "unknown", why: "No poll has completed yet." };
    }
    if (state.error) {
      return { label: label, state: "fail",
        why: "At least one admin endpoint failed: " + (state.error.message || "unknown error") };
    }
    return { label: label, state: "pass",
      why: "Every admin endpoint accepted this credential." };
  }

  /* ---------- recent requests (spec 4) ---------- */
  function recentRows() {
    if (!state.data || !state.data.recent) { return []; }
    var list = state.data.recent.requests;
    if (!Array.isArray(list)) { return []; }
    return list.filter(function (r) { return r !== null && typeof r === "object"; });
  }

  function updateRecentFreshness() {
    var rows = recentRows();
    var newest = rows.length ? String(pick(rows[0], ["ts"]) || "") : "";
    state.reqFresh = !!(newest && state.lastReqTs && newest !== state.lastReqTs);
    state.lastReqTs = newest;
  }

  function shortTime(iso) {
    var d = new Date(iso);
    if (isNaN(d.getTime())) { return iso || DASH; }
    function two(n) { return n < 10 ? "0" + n : String(n); }
    return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
  }

  function statusClass(status) {
    if (status === null) { return "st-warn"; }
    if (status < 400) { return "st-ok"; }
    if (status < 500) { return "st-warn"; }
    return "st-bad";
  }

  function buildRecentRequests() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Recent requests"));
    left.appendChild(el("div", "panel-sub",
      "Six fields. No prompt text, no response text, no client address."));
    head.appendChild(left);
    panel.appendChild(head);

    var rows = recentRows();
    if (!rows.length) {
      var e = el("div", "empty");
      e.appendChild(el("b", null, "No requests since start"));
      e.appendChild(el("div", "empty-sub",
        "Send one with the curl block and it appears here."));
      panel.appendChild(e);
      return panel;
    }

    var t = el("table", "req-table");
    var thead = el("thead"), htr = el("tr");
    var heads = [["Time", ""], ["Route", ""], ["Status", ""], ["ms", "r"], ["Tokens", "r"]];
    for (var h = 0; h < heads.length; h++) {
      htr.appendChild(el("th", heads[h][1], heads[h][0]));
    }
    thead.appendChild(htr);
    t.appendChild(thead);

    var tbody = el("tbody");
    var limit = rows.length < 6 ? rows.length : 6;
    for (var i = 0; i < limit; i++) {
      var r = rows[i], tr = el("tr");
      if (i === 0 && state.reqFresh) { tr.className = "is-new"; }
      var ts = String(pick(r, ["ts"]) || "");
      tr.appendChild(el("td", "t", shortTime(ts)));
      tr.appendChild(el("td", null, String(pick(r, ["route"]) || DASH)));
      var status = num(pick(r, ["status"]));
      var cat = String(pick(r, ["category"]) || "");
      var cell = el("td");
      cell.appendChild(el("span", "status " + statusClass(status),
        status === null ? DASH : String(status)));
      if (cat && cat !== "ok") { cell.appendChild(el("span", "cat", " " + cat)); }
      tr.appendChild(cell);
      tr.appendChild(el("td", "r", fmt(pick(r, ["latency_ms"]))));
      tr.appendChild(el("td", "r", fmt(pick(r, ["tokens"]))));
      tbody.appendChild(tr);
    }
    t.appendChild(tbody);
    panel.appendChild(t);
    return panel;
  }

  /* ---------- deployment card grid (spec 1e) ---------- */
  function countLabel(value) {
    return value === null ? DASH : String(value);
  }

  function buildDeployCards() {
    // The grid is the only surface the explicit filter touches.
    var routes = routeRecords();
    if (!routes.length) {
      var empty = el("div", "empty");
      empty.appendChild(el("b", null,
        state.filter ? "No route matches the filter" : "No deployments reporting"));
      empty.appendChild(el("div", "empty-sub", state.filter
        ? "Clear the filter in the topology strip to see every route."
        : "Cards appear as soon as /admin/health reports a deployment."));
      return empty;
    }
    var grid = el("div", "grid");
    for (var i = 0; i < routes.length; i++) {
      grid.appendChild(buildDeployCard(routes[i]));
    }
    return grid;
  }

  function buildDeployCard(rec) {
    var name = String(rec.route);
    var cls = toneClass(stateOf(rec).tone);
    var card = el("article", "card" + (cls === "down" ? " down" : ""));

    var top = el("div", "card-top");
    top.appendChild(el("div", "glyph", glyphOf(name)));

    var ident = el("div");
    ident.appendChild(el("div", "card-name", name));
    var slug = pick(rec, ["model", "model_name", "upstream_model", "litellm_model"]);
    if (slug && String(slug) !== name) {
      ident.appendChild(el("div", "card-slug", String(slug)));
    }
    top.appendChild(ident);

    var metric = el("div", "card-metric");
    var avg = avgOf(rec);
    metric.appendChild(el("div", "metric-v",
      avg === null ? DASH : Math.round(avg) + " ms"));
    var last = lastOf(rec);
    metric.appendChild(el("div", "metric-d d-flat",
      last === null ? "no sample" : "last " + Math.round(last) + " ms"));
    top.appendChild(metric);
    card.appendChild(top);

    // The state word is printed, not only coloured: the pip is a second
    // channel, never the only one.
    var foot = el("div", "card-foot");
    foot.appendChild(el("span", "pip " + cls));
    foot.appendChild(el("span", null,
      stateWord(cls) + " · " + countLabel(okOf(rec)) + " ok · " +
      countLabel(failOf(rec)) + " fail"));
    card.appendChild(foot);
    return card;
  }

  /* ---------- pipeline strip (spec 1f) ---------- */
  function buildPipelineStrip() {
    var strip = el("div", "pl-strip");
    strip.setAttribute("aria-label", "Request path");

    var serving = 0;
    var names = Object.keys(state.okNow);
    for (var i = 0; i < names.length; i++) {
      var delta = state.okNow[names[i]];
      if (typeof delta === "number" && delta > 0) { serving++; }
    }
    // Motion here means the same thing it means on the map: something
    // completed since the last poll. Otherwise the strip sits still.
    var live = serving > 0;

    var steps = [
      { label: "Client", dot: true },
      { label: "SabiRoute", hot: true },
      { label: "Health", suffix: " gate" },
      { label: "Score", suffix: " v1" },
      { label: "LiteLLM" },
      { label: "Provider" }
    ];
    for (var s = 0; s < steps.length; s++) {
      if (s > 0) { strip.appendChild(el("span", "pl-link" + (live ? " live" : ""))); }
      var step = steps[s];
      var node = el("span", "pl-node" + (step.hot ? " hot" : ""));
      if (step.dot) { node.appendChild(el("span", "pl-dot")); }
      node.appendChild(el("b", null, step.label));
      if (step.suffix) { node.appendChild(document.createTextNode(step.suffix)); }
      strip.appendChild(node);
    }
    return strip;
  }

  /* ---------- lifecycle (spec 5) ----------
     Three server-side gates decide whether this works: admin auth, loopback
     only, and SABIROUTE_ALLOW_LIFECYCLE=1. The console cannot see the env gate
     from here - the spec defines no discovery surface - so the buttons are
     always offered and the gate's own 403 is shown verbatim on attempt. That
     is why the footer states the condition rather than hiding the controls. */
  var LIFECYCLE_COPY = {
    restart: {
      title: "Restart the gateway?",
      body: "The gateway will stop serving for a few seconds.",
      confirm: "Restart",
      banner: "Gateway restarting…"
    },
    shutdown: {
      title: "Shut down the gateway?",
      body: "The gateway will stop until started again.",
      confirm: "Shut down",
      banner: "Gateway shutting down…"
    }
  };

  function authHeader() {
    var key = readKey();
    return key ? { Authorization: "Bearer " + key } : {};
  }

  function confirmLifecycle(action) {
    var copy = LIFECYCLE_COPY[action];
    if (!copy) { return; }
    var back = el("div", "modal-back");
    var box = el("div", "modal");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-labelledby", "lifecycle-title");

    var title = el("h3", "modal-title", copy.title);
    title.id = "lifecycle-title";
    box.appendChild(title);
    box.appendChild(el("p", "modal-body", copy.body));

    var row = el("div", "modal-actions");
    var closed = false;
    function close() {
      if (closed) { return; }
      closed = true;
      if (back.parentNode) { back.parentNode.removeChild(back); }
      document.removeEventListener("keydown", onKey);
    }
    function onKey(e) { if (e.key === "Escape") { close(); } }

    var cancel = el("button", "btn", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", close);

    var go = el("button", "btn is-stop", copy.confirm);
    go.type = "button";
    go.addEventListener("click", function () { close(); postLifecycle(action); });

    row.appendChild(cancel);
    row.appendChild(go);
    box.appendChild(row);
    back.appendChild(box);
    back.addEventListener("click", function (e) { if (e.target === back) { close(); } });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(back);
    go.focus();
  }

  function postLifecycle(action) {
    fetch("/admin/gateway/" + action, {
      method: "POST",
      credentials: "omit",
      cache: "no-store",
      headers: authHeader()
    }).then(function (response) {
      if (response.status === 403) {
        return response.json().then(function (body) {
          toast(body.detail || "Lifecycle is disabled");
        }, function () { toast("Lifecycle refused (403)"); });
      }
      if (!response.ok) {
        toast("Lifecycle call failed (" + response.status + ")");
        return;
      }
      startReconnect(action);
    }, function () {
      toast("Lifecycle call failed: network");
    });
  }

  function startReconnect(action) {
    state.reconnecting = true;
    state.reconnectFailed = false;
    state.reconnectBanner = (LIFECYCLE_COPY[action] || {}).banner || "Reconnecting…";
    state.reconnectUntil = Date.now() + 30000;
    document.body.classList.add("is-reconnecting");
    renderStage();
    pollUntilBack();
  }

  function stopReconnect(failed) {
    state.reconnecting = false;
    state.reconnectFailed = !!failed;
    document.body.classList.remove("is-reconnecting");
    renderStage();
  }

  function pollUntilBack() {
    if (!state.reconnecting) { return; }
    fetch(ENDPOINTS.health, {
      credentials: "omit",
      cache: "no-store",
      headers: authHeader()
    }).then(function (response) {
      if (response.ok) {
        stopReconnect(false);
        load();
        return;
      }
      nextReconnectPoll();
    }, function () {
      nextReconnectPoll();
    });
  }

  function nextReconnectPoll() {
    if (Date.now() > state.reconnectUntil) {
      // A spinner that never resolves is a lie; say it plainly instead.
      stopReconnect(true);
      return;
    }
    window.setTimeout(pollUntilBack, 1000);
  }

  function buildReconnectBanner() {
    if (!state.reconnecting && !state.reconnectFailed) { return null; }
    var banner = el("div", "banner" + (state.reconnectFailed ? " is-bad" : ""));
    banner.setAttribute("role", "status");
    banner.appendChild(el("b", null, state.reconnectFailed
      ? "Gateway did not come back."
      : state.reconnectBanner));
    banner.appendChild(el("span", null, state.reconnectFailed
      ? " Start it manually."
      : " Polling /admin/health once a second."));
    return banner;
  }

  function buildFoot() {
    var foot = el("div", "stage-foot");
    var sentence = el("span");
    sentence.appendChild(document.createTextNode("Read-only except "));
    sentence.appendChild(el("b", null, "Restart"));
    sentence.appendChild(document.createTextNode(" and "));
    sentence.appendChild(el("b", null, "Shut down"));
    sentence.appendChild(document.createTextNode(
      ", which stop the gateway. They are disabled unless "));
    sentence.appendChild(el("code", null, "SABIROUTE_ALLOW_LIFECYCLE=1"));
    sentence.appendChild(document.createTextNode("."));
    foot.appendChild(sentence);
    foot.appendChild(el("span", null, "SabiRoute decides. LiteLLM executes."));
    return foot;
  }

  /* ---------- motion ---------- */
  function stamp() {
    var d = new Date();
    function two(n) { return n < 10 ? "0" + n : String(n); }
    return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
  }

  function load() {
    var names = Object.keys(ENDPOINTS), jobs = [];
    for (var i = 0; i < names.length; i++) {
      (function (name) {
        jobs.push(getJSON(ENDPOINTS[name]).then(
          function (v) { return { name: name, ok: true, value: v }; },
          function (e) { return { name: name, ok: false, error: e }; }
        ));
      })(names[i]);
    }

    return Promise.all(jobs).then(function (res) {
      var data = {}, firstErr = null;
      for (var i = 0; i < res.length; i++) {
        if (res[i].ok) { data[res[i].name] = res[i].value; }
        else if (!firstErr) { firstErr = res[i].error; }
      }
      state.data = data;
      state.caps = data.caps || null;
      state.error = firstErr;
      state.keyRejected = !!(firstErr && firstErr.code === "AUTH");
      state.updatedAt = stamp();
      updateOkDeltas();
      updateRecentFreshness();
      renderRail();
      renderStage();
      if (state.keyRejected) { toast("Credential rejected - cleared"); }
    });
  }

  function routeFromHash() {
    var id = (window.location.hash || "").replace(/^#/, "");
    for (var i = 0; i < VIEWS.length; i++) {
      if (VIEWS[i].id === id) { state.view = id; return; }
    }
    state.view = "overview";
  }

  function boot() {
    routeFromHash();
    window.addEventListener("hashchange", function () {
      routeFromHash();
      renderRail();
      renderStage();
    });

    // Esc clears the topology selection and any table filter: the same
    // affordance as the strip's buttons, reachable without a mouse.
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") { return; }
      if (!state.sel && !state.hover && !state.filter) { return; }
      state.sel = "";
      state.hover = "";
      state.filter = "";
      renderStage();
    });

    // The map swaps between the ellipse and the narrow spine at 900px. Watch
    // the boundary rather than polling it, so the swap is not deferred to the
    // next 15-second poll.
    var narrowNow = window.matchMedia(TOPO_NARROW).matches;
    window.addEventListener("resize", function () {
      var narrow = window.matchMedia(TOPO_NARROW).matches;
      if (narrow === narrowNow) { return; }
      narrowNow = narrow;
      renderStage();
    });
    renderRail();
    renderStage();
    load();
    window.setInterval(load, POLL_MS);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
