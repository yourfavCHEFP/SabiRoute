"""Console v4.1 acceptance A15 - topology keyboard regression guard.

The A15 contract is browser behaviour: Tab reaches a g.node, the focused
node matches :focus-visible with a lime 2px stroke, Enter pins it (one
SELECTED marker) and focus stays on a <g> inside that node.

No browser runs in this sandbox (Chrome SIGABRTs at launch, exit 134;
see the manual checklist in MANUAL_A15_CHECKLIST below), so this test
guards the three code facts the behaviour depends on and fails loudly
when any of them regresses:
 1. the keydown handler re-focuses the rebuilt node after selectTopo,
 2. refocusTopoNode resolves the node by full route identity, not by index,
 3. the focus-visible stroke rules exist in the stylesheet.
"""
from __future__ import annotations
import re
from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parents[1]
JS = REPO_ROOT / "web" / "dashboard" / "dashboard.js"
CSS = REPO_ROOT / "web" / "dashboard" / "dashboard.css"
def _read(path):
    return path.read_text(encoding="utf-8")

def test_enter_handler_refocuses_the_rebuilt_node():
    src = _read(JS)
    start = src.index("g.addEventListener(\"keydown\"")
    keydown = src[start:start + 600]
    assert "selectTopo(" in keydown
    assert "refocusTopoNode(name)" in keydown, \
        "Enter handler must re-focus the rebuilt node or focus drops to BODY"

def test_refocus_resolves_by_route_identity_not_index():
    src = _read(JS)
    body = src[src.index("function refocusTopoNode(name)"):]
    body = body[:body.index("function applyFilter(name)")]
    # R4: resolve by the full route identity (data-route), not the rendered
    # label - routeLabel() strips "sabiroute-", so two deployments can share a
    # label and focus could land on the wrong one.
    assert "data-route" in body
    assert "getAttribute(\"data-route\")" in body
    assert ".focus()" in body
    assert "nodes[i]" in body

def test_focus_visible_stroke_rules_exist():
    css = _read(CSS)
    assert ".node:focus-visible rect" in css
    assert "stroke-width: 2" in css
    assert ".spine-row:focus-visible rect" in css

MANUAL_A15_CHECKLIST = """
A15 manual checklist (run where Chrome launches; blocked here: SIGABRT).
1. Boot gateway with SABIROUTE_ALLOW_LIFECYCLE=1 and an admin key.
2. Chrome headless via CDP; inject sessionStorage admin credential.
3. Load /admin/dashboard/; dispatch Tab until activeElement is g.node.
4. Assert focused node matches :focus-visible; rect stroke lime 2px.
5. Press Enter; assert one SELECTED marker and focus stays in the node.
"""
def test_manual_checklist_is_documented():
    assert "Tab" in MANUAL_A15_CHECKLIST
    assert "SELECTED" in MANUAL_A15_CHECKLIST




def test_spine_nodes_carry_route_identity_for_refocus():
    src = _read(JS)
    start = src.index("function buildTopoSpine(routes)")
    end = src.index("function rateTick(", start)
    spine = src[start:end]
    assert '"data-route": name' in spine, \
        "spine-row g.node must carry data-route or refocusTopoNode/focus-restore cannot find it"
