/* Phase 46 slice 46.3 (FS-014): read-only seat panel.
   Consumes GET /dashboard/seats (admin-auth). Renders unknown honestly:
   never maps unknown -> stopped, never shows $0.00 for unknown spend.
   No mutating calls. Vanilla DOM APIs only. */
(function () {
  "use strict";
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function stateLabel(s, stale) { return stale ? "Stale" : (s && s.state ? s.state : "unknown"); }
  function loadSeats(container) {
    var key = "";
    try {
      key = window.sessionStorage.getItem("sabiroute.console.admincredential") || "";
    } catch (e) { key = ""; }
    var headers = { Accept: "application/json" };
    if (key) { headers.Authorization = "Bearer " + key; }
    return fetch("/dashboard/seats", {
      method: "GET", headers: headers, credentials: "omit", cache: "no-store"
    }).then(function (res) {
      if (res.status === 404) {
        return { state: "unknown", error: "unavailable (404)" };
      }
      if (!res.ok) { return { state: "unknown", error: "HTTP " + res.status }; }
      return res.json();
    }).then(function (payload) {
      window.SabiRouteSeats.render(container, payload);
    }).catch(function () {
      window.SabiRouteSeats.render(container, { state: "unknown", error: "unreachable" });
    });
  }
  window.SabiRouteSeats = {
    load: loadSeats,
    render: function (container, payload) {
      container.textContent = "";
      var head = el("div", "seats-panel-head");
      head.appendChild(el("span", "seats-panel-title", "Seats"));
      head.appendChild(el("span", "seats-panel-freshness", stateLabel(payload, payload && payload.stale)));
      container.appendChild(head);
      if (!payload || payload.state === "unknown") {
        container.appendChild(el("p", "seats-panel-unknown", "unknown" + (payload && payload.error ? ": " + payload.error : "")));
        return;
      }
      var list = el("ul", "seats-panel-list");
      (payload.seats || []).forEach(function (s) {
        var li = el("li", "seat-row");
        var spend = s.budget_usd == null ? "unknown" : "$" + s.budget_usd;
        li.appendChild(el("span", "seat-name", s.name || "unknown"));
        li.appendChild(el("span", "seat-role", s.role || "-"));
        li.appendChild(el("span", "seat-state", s.state === "unknown" ? "unknown" : s.state));
        li.appendChild(el("span", "seat-isolation", (s.isolation_label || s.isolation_declared || "none") + " / detected: " + (s.isolation_detected || "unknown")));
        li.appendChild(el("span", "seat-uptime", s.uptime_s == null ? "unknown" : Math.round(s.uptime_s) + "s"));
        li.appendChild(el("span", "seat-activity", s.last_activity || "unknown"));
        li.appendChild(el("span", "seat-budget", spend));
        list.appendChild(li);
      });
      container.appendChild(list);
      if (payload.empty_reason) container.appendChild(el("p", "seats-panel-empty", payload.empty_reason));
    }
  };
})();

  function bootSeatsPanel() {
    var container = document.getElementById("seats-panel");
    if (!container || !window.SabiRouteSeats) { return; }
    window.SabiRouteSeats.load(container);
    window.setInterval(function () {
      window.SabiRouteSeats.load(container);
    }, 15000);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootSeatsPanel);
  } else {
    bootSeatsPanel();
  }
