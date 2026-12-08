"""Live ACP interop — a real peer process, a real socket, a real client.

TBR-15 slice 2 shipped the ACP *resolver*: a peer name maps to a configured
URL and nothing else. That proves the trust boundary but not that we can
actually talk to a peer. This script stands up a real peer on a real port and
drives ``AcpClient.send`` against it over TCP.

Run:  python scripts/acp_live_interop.py
Exit: 0 if every check passes, 1 otherwise.
"""

from __future__ import annotations

import asyncio
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sabiroute.agent_protocols.acp import (  # noqa: E402
    AcpClient,
    AcpDisabledError,
    AcpPeer,
    AcpPeerError,
    AcpSettings,
    InsecurePeerError,
    UnknownPeerError,
    validate_peers,
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _peer_app() -> FastAPI:
    """A stand-in peer: echoes the payload back with its own marker."""
    app = FastAPI()

    @app.post("/")
    async def handle(request: Request) -> dict[str, Any]:
        payload = await request.json()
        return {"peer_says": "hello", "echo": payload}

    @app.post("/not-json")
    async def not_json() -> Any:
        from fastapi.responses import PlainTextResponse

        return PlainTextResponse("this is not json")

    return app


class _Server:
    def __init__(self, app: Any, port: int) -> None:
        self._server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
        )
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> _Server:
        self._thread.start()
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if self._server.started:
                return self
            time.sleep(0.02)
        raise RuntimeError("peer did not start within 15s")

    def __exit__(self, *exc: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10.0)


async def _run_checks(base: str) -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))

    # 1. Disabled client makes no call at all (D-15-A).
    off = AcpClient(AcpSettings(enabled=False, peers=[]))
    try:
        await off.send("anything", {})
        check("disabled client refuses", False, "no error raised")
    except AcpDisabledError:
        check("disabled client refuses", True, "AcpDisabledError")

    # 2. An unconfigured peer is unreachable by name (D-15-E).
    on = AcpClient(
        AcpSettings(
            enabled=True,
            peers=[AcpPeer(name="local", base_url=base)],
        )
    )
    try:
        await on.send("not-configured", {})
        check("unknown peer refused", False, "no error raised")
    except UnknownPeerError:
        check("unknown peer refused", True, "UnknownPeerError")

    # 3. A configured peer is reached over a real socket.
    answer = await on.send("local", {"prompt": "ping"})
    check(
        "configured peer reached over TCP",
        answer["status"] == 200
        and answer["body"].get("peer_says") == "hello"
        and answer["body"].get("echo") == {"prompt": "ping"},
        f"status={answer['status']} peer={answer['peer']}",
    )

    # 4. A peer that answers non-JSON is an error, not a silent pass.
    bad = AcpClient(
        AcpSettings(
            enabled=True,
            peers=[AcpPeer(name="bad", base_url=f"{base}/not-json")],
        )
    )
    try:
        await bad.send("bad", {})
        check("non-JSON peer rejected", False, "no error raised")
    except AcpPeerError:
        check("non-JSON peer rejected", True, "AcpPeerError")

    # 5. An unreachable peer is an error, not a hang.
    dead = AcpClient(
        AcpSettings(
            enabled=True,
            peers=[
                AcpPeer(name="dead", base_url=f"http://127.0.0.1:{_free_port()}")
            ],
            timeout_seconds=2.0,
        )
    )
    try:
        await dead.send("dead", {})
        check("unreachable peer rejected", False, "no error raised")
    except AcpPeerError:
        check("unreachable peer rejected", True, "AcpPeerError")

    # 6. A public peer is refused at startup (D-15-F).
    try:
        validate_peers(
            AcpSettings(
                enabled=True,
                peers=[AcpPeer(name="public", base_url="http://example.com")],
            )
        )
        check("public peer refused at startup", False, "no error raised")
    except InsecurePeerError:
        check("public peer refused at startup", True, "InsecurePeerError")

    return results


def main() -> int:
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    with _Server(_peer_app(), port):
        results = asyncio.run(_run_checks(base))

    width = max(len(name) for name, _, _ in results)
    failed = 0
    for name, ok, detail in results:
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"{mark}  {name.ljust(width)}  {detail}")
    print(f"\n{len(results) - failed}/{len(results)} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
