/* ============================================================
   SabiRoute Console - v3
   Vanilla IIFE. No framework, no build step, no external asset.
   DOM is built with createElement/textContent only.
   Strictly read-only: GET against the five admin endpoints.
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
    usage: "/admin/usage"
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
    updatedAt: null,
    filter: ""
  };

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
    btext.appendChild(el("div", "brand-ver", "CONSOLE · READ-ONLY"));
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
    foot.appendChild(actions);
    railEl.appendChild(foot);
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
    stageEl.appendChild(buildVerdict());

    if (state.view === "overview") { renderOverview(); }
    else if (state.view === "routing") { renderRoutes(); }
    else if (state.view === "latency") { renderLatency(); }
    else if (state.view === "errors") { renderErrors(); }
    else { renderTokens(); }

    stageEl.appendChild(buildFoot());
    armTopology();
  }

  function buildTopbar() {
    var bar = el("div", "topbar");
    var left = el("div");
    var view = VIEWS.filter(function (v) { return v.id === state.view; })[0] || VIEWS[0];
    left.appendChild(el("h1", "page-title", view.title));
    left.appendChild(el("div", "page-sub", view.sub + " · nothing on this page changes gateway state"));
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
    stageEl.appendChild(buildStats());
    stageEl.appendChild(buildTopologyPanel());
    stageEl.appendChild(buildTopRoutesPanel());
    var split = el("div", "split");
    split.appendChild(buildErrorsPanel());
    split.appendChild(buildTokensPanel());
    stageEl.appendChild(split);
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

  function buildTopologyPanel() {
    var panel = el("section", "panel");
    var head = el("div", "panel-head");
    var left = el("div");
    left.appendChild(el("h2", "panel-title", "Provider topology"));
    var deps = deployments(), up = 0;
    for (var i = 0; i < deps.length; i++) { if (stateOf(deps[i]).tone === "up") { up++; } }
    left.appendChild(el("div", "panel-sub", up + " active · " + (deps.length - up) + " not active"));
    head.appendChild(left);

    var legend = el("div", "legend");
    legend.appendChild(legendItem("up", "Active"));
    legend.appendChild(legendItem("warn", "Held"));
    legend.appendChild(legendItem("bad", "Error"));
    legend.appendChild(legendItem("unknown", "Unknown"));
    head.appendChild(legend);
    panel.appendChild(head);

    var body = el("div", "panel-body flush");
    var topo = el("div", "topology");
    topo.id = "topology";

    var ambient = document.createElement("canvas");
    ambient.className = "ambient";
    ambient.setAttribute("aria-hidden", "true");
    topo.appendChild(ambient);

    var layer = document.createElement("canvas");
    layer.className = "layer";
    layer.setAttribute("role", "img");
    layer.setAttribute("aria-label", "Deployment topology: SabiRoute hub and its provider deployments");
    topo.appendChild(layer);

    if (!deps.length) {
      var empty = el("div", "topology-empty");
      var ei = el("span", "te-ico");
      ei.appendChild(icon("hub", 22));
      empty.appendChild(ei);
      empty.appendChild(el("div", "te-title", "No provider telemetry yet"));
      empty.appendChild(el("div", "te-sub",
        "The hub is shown alone. Provider nodes appear as soon as /admin/health reports a deployment."));
      topo.appendChild(empty);
    }

    body.appendChild(topo);
    panel.appendChild(body);
    return panel;
  }

  function legendItem(kind, label) {
    var s = el("span", "legend-item");
    s.appendChild(el("span", "legend-dot " + kind));
    s.appendChild(el("span", null, label));
    return s;
  }

  function routeRecords() {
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
    var q = state.filter.trim().toLowerCase();
    if (q) {
      out = out.filter(function (r) { return String(r.route).toLowerCase().indexOf(q) !== -1; });
    }
    return out;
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

  function buildFoot() {
    var foot = el("div", "stage-foot");
    foot.appendChild(el("span", null, "Read-only. Nothing on this page changes gateway state."));
    foot.appendChild(el("span", null, "SabiRoute decides. LiteLLM executes."));
    return foot;
  }

  /* ---------- motion ---------- */
  var motion = { raf: 0, ro: null, nodes: [] };

  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function sizeCanvas(c) {
    var r = c.getBoundingClientRect();
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = Math.max(1, Math.round(r.width));
    var h = Math.max(1, Math.round(r.height));
    c.width = Math.round(w * dpr);
    c.height = Math.round(h * dpr);
    var ctx = c.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx: ctx, w: w, h: h };
  }

  function buildAmbient() {
    var rand = mulberry32(151515);
    var rings = [
      { frac: 0.30, count: 12, period: 46, tilt: -8, dir: 1 },
      { frac: 0.47, count: 15, period: 54, tilt: -3, dir: -1 },
      { frac: 0.64, count: 17, period: 64, tilt: 4, dir: 1 },
      { frac: 0.83, count: 20, period: 78, tilt: 9, dir: -1 }
    ];
    var nodes = [];
    for (var i = 0; i < rings.length; i++) {
      var g = rings[i];
      for (var k = 0; k < g.count; k++) {
        nodes.push({
          frac: g.frac, period: g.period,
          tilt: (g.tilt * Math.PI) / 180, dir: g.dir,
          phase: (k / g.count) * Math.PI * 2 + rand() * 0.25,
          drift: rand() * Math.PI * 2,
          r: 0.9 + rand() * 1.5
        });
      }
    }
    return nodes;
  }

  function readColors() {
    var cs = getComputedStyle(document.documentElement);
    function v(n, d) { var x = cs.getPropertyValue(n).trim(); return x || d; }
    return {
      lime: v("--lime", "#C8FF7A"),
      amber: v("--amber", "#E3A73C"),
      bad: v("--bad", "#FF6B5E"),
      text3: v("--text-3", "#82827A"),
      border: v("--border", "#2E2E2A"),
      panel: v("--panel", "#151513"),
      text: v("--text", "#F2F2F0")
    };
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  function armTopology() {
    if (motion.raf) { window.cancelAnimationFrame(motion.raf); motion.raf = 0; }
    var topo = document.getElementById("topology");
    if (!topo) { return; }
    var ambient = topo.querySelector("canvas.ambient");
    var layer = topo.querySelector("canvas.layer");
    if (!ambient || !layer) { return; }

    topo.style.height = "360px";
    if (!motion.nodes.length) { motion.nodes = buildAmbient(); }

    var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var a = sizeCanvas(ambient);
    var l = sizeCanvas(layer);
    var deps = deployments();

    if (motion.ro) { motion.ro.disconnect(); }
    if (typeof ResizeObserver !== "undefined") {
      motion.ro = new ResizeObserver(function () {
        a = sizeCanvas(ambient);
        l = sizeCanvas(layer);
        drawAmbient(a, 0);
        drawLayer(l, 0, deps, reduce);
      });
      motion.ro.observe(topo);
    }

    var last = 0, acc = 0;
    function frame(t) {
      motion.raf = window.requestAnimationFrame(frame);
      if (!last) { last = t; }
      var dt = t - last;
      last = t;
      if (dt > 200) { dt = 200; }
      acc += dt;
      if (acc < 33) { return; }
      acc = 0;
      drawAmbient(a, t);
      drawLayer(l, t, deps, reduce);
    }

    drawAmbient(a, 0);
    drawLayer(l, 0, deps, reduce);
    if (!reduce) { motion.raf = window.requestAnimationFrame(frame); }
  }

  function drawAmbient(cs, t) {
    var ctx = cs.ctx, w = cs.w, h = cs.h, col = readColors();
    ctx.clearRect(0, 0, w, h);
    var cx = w / 2, cy = h * 0.52;
    var base = Math.min(w, h) * 0.62;

    for (var i = 0; i < motion.nodes.length; i++) {
      var n = motion.nodes[i];
      var ang = n.phase + (t / 1000) * ((Math.PI * 2) / n.period) * n.dir;
      var drift = 1 + 0.014 * Math.sin((Math.PI * 2 * t) / 96000 + n.drift);
      var rad = base * n.frac * drift;
      var px = Math.cos(ang) * rad;
      var py = Math.sin(ang) * rad * 0.58;
      var x = cx + px * Math.cos(n.tilt) - py * Math.sin(n.tilt);
      var y = cy + px * Math.sin(n.tilt) + py * Math.cos(n.tilt);
      ctx.beginPath();
      ctx.arc(x, y, n.r, 0, Math.PI * 2);
      ctx.fillStyle = col.lime;
      ctx.globalAlpha = 0.55;
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    var rings = [0.30, 0.47, 0.64, 0.83], tilts = [-8, -3, 4, 9];
    ctx.strokeStyle = col.border;
    ctx.globalAlpha = 0.42;
    ctx.lineWidth = 1;
    for (var r = 0; r < rings.length; r++) {
      var rl = base * rings[r];
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate((tilts[r] * Math.PI) / 180);
      ctx.beginPath();
      ctx.ellipse(0, 0, rl, rl * 0.58, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
    ctx.globalAlpha = 1;
  }

  function drawLayer(cs, t, deps, reduce) {
    var ctx = cs.ctx, w = cs.w, h = cs.h, col = readColors();
    ctx.clearRect(0, 0, w, h);
    var cx = w / 2, cy = h / 2;
    var ringR = Math.min(w, h) * 0.34;

    var pts = [];
    for (var i = 0; i < deps.length; i++) {
      var ang = (i / Math.max(1, deps.length)) * Math.PI * 2 - Math.PI / 2;
      var wob = reduce ? 0 : Math.sin(t / 2400 + i) * 3;
      pts.push({
        x: cx + Math.cos(ang) * (ringR + wob),
        y: cy + Math.sin(ang) * (ringR * 0.72 + wob),
        rec: deps[i],
        st: stateOf(deps[i])
      });
    }

    for (var e = 0; e < pts.length; e++) {
      var p = pts[e];
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.quadraticCurveTo((cx + p.x) / 2, (cy + p.y) / 2 - 14, p.x, p.y);
      ctx.strokeStyle = p.st.tone === "up" ? col.lime
                     : p.st.tone === "warn" ? col.amber
                     : p.st.tone === "bad" ? col.bad : col.border;
      ctx.globalAlpha = 0.28;
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    ctx.globalAlpha = 1;

    ctx.font = "11px ui-monospace, SFMono-Regular, Menlo, monospace";
    ctx.textBaseline = "middle";
    for (var n = 0; n < pts.length; n++) {
      var q = pts[n];
      var pulse = reduce ? 0.5 : (Math.sin(t / 900 + n) + 1) / 2;
      var toneCol = q.st.tone === "up" ? col.lime
                  : q.st.tone === "warn" ? col.amber
                  : q.st.tone === "bad" ? col.bad : col.text3;
      var label = String(pick(q.rec, ["route", "model", "model_name", "name", "key"]) || DASH);
      var tw = ctx.measureText(label).width;
      var bw = tw + 34, bh = 26;
      var bx = q.x - bw / 2, by = q.y - bh / 2;

      roundRect(ctx, bx, by, bw, bh, 7);
      ctx.fillStyle = col.panel;
      ctx.fill();
      ctx.strokeStyle = toneCol;
      ctx.globalAlpha = 0.5 + 0.3 * pulse;
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.globalAlpha = 1;

      ctx.beginPath();
      ctx.arc(bx + bw - 9, q.y, 2.6, 0, Math.PI * 2);
      ctx.fillStyle = toneCol;
      ctx.globalAlpha = 0.55 + 0.45 * pulse;
      ctx.fill();
      ctx.globalAlpha = 1;

      ctx.fillStyle = col.text;
      ctx.textAlign = "left";
      ctx.fillText(label, bx + 9, q.y);
    }

    var hw = 128, hh = 42;
    roundRect(ctx, cx - hw / 2, cy - hh / 2, hw, hh, 10);
    ctx.fillStyle = col.panel;
    ctx.fill();
    ctx.strokeStyle = col.lime;
    ctx.globalAlpha = reduce ? 0.7 : 0.55 + 0.25 * ((Math.sin(t / 1400) + 1) / 2);
    ctx.lineWidth = 1.4;
    ctx.stroke();
    ctx.globalAlpha = 1;

    ctx.fillStyle = col.lime;
    ctx.font = "600 12px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("SabiRoute", cx, cy);
    ctx.textAlign = "left";
  }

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
      state.error = firstErr;
      state.keyRejected = !!(firstErr && firstErr.code === "AUTH");
      state.updatedAt = stamp();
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
