/* Landing / demo surface for the Pulse Flow (04) direction.
 *
 * External because the dashboard mount sends
 *   content-security-policy: default-src 'self'; script-src 'self'
 * which blocks inline <script> outright — an inline copy of this file loaded
 * as text and never executed, leaving the stage empty.
 *
 * Everything here is an injected fixture. Nothing polls the gateway.
 */
(function () {
  "use strict";

  var NS = "http://www.w3.org/2000/svg";
  var VB_W = 1200, VB_H = 560, CX = 600, CY = 300, RX = 419, RY = 250;

  /* Injected fixture, deliberately fixed rather than random: it keeps the
     demo reproducible, and mixing the three non-up states proves the state
     language reads at a glance. */
  var FIXTURE = [
    { name: "cerebras",     state: "up",      glyph: "CE" },
    { name: "cloudflare",   state: "up",      glyph: "CL" },
    { name: "cohere",       state: "up",      glyph: "CO" },
    { name: "deepinfra",    state: "up",      glyph: "DE" },
    { name: "gemini",       state: "up",      glyph: "GE" },
    { name: "groq",         state: "up",      glyph: "GR" },
    { name: "huggingface",  state: "held",    glyph: "HF" },
    { name: "kimi",         state: "up",      glyph: "KI" },
    { name: "minimax",      state: "down",    glyph: "MI" },
    { name: "nvidia",       state: "up",      glyph: "NV" },
    { name: "openai",       state: "up",      glyph: "AI" },
    { name: "openrouter",   state: "up",      glyph: "RO" },
    { name: "pollinations", state: "unknown", glyph: "PO" },
    { name: "together",     state: "up",      glyph: "TO" }
  ];

  function el(tag, attrs) {
    var n = document.createElementNS(NS, tag);
    if (attrs) {
      for (var k in attrs) {
        if (Object.prototype.hasOwnProperty.call(attrs, k)) {
          n.setAttribute(k, String(attrs[k]));
        }
      }
    }
    return n;
  }

  function spokePoint(i, n) {
    // Start at the top and go clockwise, so the names read in the
    // alphabetical order they are listed in.
    var a = (i / n) * Math.PI * 2 - Math.PI / 2;
    return { x: CX + RX * Math.cos(a), y: CY + RY * Math.sin(a) };
  }

  var reduced = !!(window.matchMedia &&
                   window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  var SVG = el("svg", {
    "class": "topo-svg",
    viewBox: "0 0 " + VB_W + " " + VB_H,
    preserveAspectRatio: "xMidYMid meet",
    role: "img",
    "aria-label": "SabiRoute provider topology: " + FIXTURE.length +
      " providers arranged around a central hub. Demo surface with injected fixtures."
  });

  var gSpokes = el("g"), gTrails = el("g"), gArrive = el("g"),
      gNodes = el("g"), gHub = el("g");

  FIXTURE.forEach(function (rec, i) {
    var p = spokePoint(i, FIXTURE.length);
    var inward = "M" + p.x.toFixed(1) + " " + p.y.toFixed(1) + " L" + CX + " " + CY;
    var outward = "M" + CX + " " + CY + " L" + p.x.toFixed(1) + " " + p.y.toFixed(1);

    gSpokes.appendChild(el("path", { "class": "spoke " + rec.state, d: outward }));

    /* Streaming trail: short dashes with a long gap, flowing provider -> hub.
       Continuous on purpose — this is the demo surface, where "alive" is the
       point. The live console keeps its equivalent ambient layer separate
       from the causal traffic packets so A14 still holds there. */
    if (!reduced) {
      var stream = el("path", {
        "class": "trail " + rec.state,
        d: inward,
        pathLength: "100",
        "stroke-dasharray": "3 11",
        "stroke-dashoffset": "100"
      });
      stream.appendChild(el("animate", {
        attributeName: "stroke-dashoffset",
        from: "100", to: "0",
        dur: "1.9s",
        repeatCount: "indefinite",
        begin: (i * 0.11).toFixed(2) + "s"
      }));
      gTrails.appendChild(stream);
    }

    // arrival ring at the node, on the same stagger as its trail
    if (!reduced) {
      var ring = el("circle", {
        "class": "arrive",
        cx: p.x.toFixed(1), cy: p.y.toFixed(1), r: "24", opacity: "0"
      });
      ring.appendChild(el("animate", {
        attributeName: "r", from: "24", to: "40",
        dur: "1.9s", repeatCount: "indefinite",
        begin: (i * 0.11).toFixed(2) + "s"
      }));
      ring.appendChild(el("animate", {
        attributeName: "opacity", values: "0;.55;0",
        dur: "1.9s", repeatCount: "indefinite",
        begin: (i * 0.11).toFixed(2) + "s"
      }));
      gArrive.appendChild(ring);
    }

    var g = el("g", { "class": "node " + rec.state });
    g.appendChild(el("rect", {
      x: (p.x - 22).toFixed(1), y: (p.y - 22).toFixed(1),
      width: 44, height: 44, rx: 12
    }));
    var glyph = el("text", { x: p.x.toFixed(1), y: (p.y + 4).toFixed(1) });
    glyph.textContent = rec.glyph;
    g.appendChild(glyph);

    var dx = p.x - CX, dy = p.y - CY;
    var len = Math.sqrt(dx * dx + dy * dy) || 1;
    var lx = p.x + (dx / len) * 38;
    var ly = p.y + (dy / len) * 26;
    var anchor = lx < CX - 70 ? "end" : (Math.abs(lx - CX) < 70 ? "middle" : "start");
    var label = el("text", {
      "class": "node-label", x: lx.toFixed(1), y: (ly + 4).toFixed(1)
    });
    label.textContent = rec.name;
    /* Set through the CSSOM, not a style attribute: a style attribute on SVG
       text did not parse into CSSOM in the live console, which silently
       centred every label on its own node. */
    label.style.textAnchor = anchor;
    g.appendChild(label);

    gNodes.appendChild(g);
  });

  // hub: halo, expanding ripples, core, then the wordmark
  gHub.appendChild(el("circle", { "class": "hub-halo", cx: CX, cy: CY, r: 92 }));
  if (!reduced) {
    [0, 0.53, 1.06].forEach(function (delay) {
      var rip = el("circle", {
        "class": "ripple", cx: CX, cy: CY, r: 56, opacity: "0"
      });
      rip.appendChild(el("animate", {
        attributeName: "r", from: "56", to: "118",
        dur: "1.6s", repeatCount: "indefinite",
        begin: delay.toFixed(2) + "s"
      }));
      rip.appendChild(el("animate", {
        attributeName: "opacity", values: "0;.5;0",
        dur: "1.6s", repeatCount: "indefinite",
        begin: delay.toFixed(2) + "s"
      }));
      gHub.appendChild(rip);
    });
  }
  gHub.appendChild(el("circle", { "class": "hub-core", cx: CX, cy: CY, r: 54 }));
  var ht = el("text", { "class": "hub-t", x: CX, y: CY - 3 });
  ht.textContent = "SABIROUTE";
  var hs = el("text", { "class": "hub-s", x: CX, y: CY + 12 });
  hs.textContent = FIXTURE.length + " ROUTES";
  gHub.appendChild(ht);
  gHub.appendChild(hs);

  // paint order: spokes below trails, trails below nodes, hub on top
  SVG.appendChild(gSpokes);
  SVG.appendChild(gTrails);
  SVG.appendChild(gArrive);
  SVG.appendChild(gNodes);
  SVG.appendChild(gHub);

  var host = document.getElementById("topo");
  if (host) { host.appendChild(SVG); }

  var up = FIXTURE.filter(function (r) { return r.state === "up"; }).length;
  var upEl = document.getElementById("s-up");
  if (upEl) { upEl.textContent = up + " / " + FIXTURE.length; }
})();
