"""Live A2A interop — a real socket, a real HTTP client, no TestClient.

The TBR-15 tests drive the app through ``TestClient``, which is in-process
ASGI: it never opens a socket, never serialises a request over the wire, and
never exercises the server's own HTTP stack. That is enough to prove the
handlers are wired; it is not enough to prove another agent can talk to us.

This script closes that gap. It binds uvicorn to a real loopback port and
speaks to it with ``httpx`` over TCP, the way a peer would.

Run:  python scripts/a2a_live_interop.py
Exit: 0 if every check passes, 1 otherwise.
"""

from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from conftest import (  # noqa: E402
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
)

from sabiroute.agent_protocols.a2a import A2ASettings  # noqa: E402
from sabiroute.agent_protocols.acp import AcpSettings  # noqa: E402
from sabiroute.config.models import AgentProtocolsSettings  # noqa: E402
from sabiroute.gateway import build_gateway_state  # noqa: E402
from sabiroute.main import create_app  # noqa: E402
from sabiroute.security.keys import issue_api_key  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _build() -> tuple[Any, str, str]:
    """State, an unrestricted key, and a key limited to one model."""
    config = make_config().model_copy(
        update={
            "agent_protocols": AgentProtocolsSettings(
                a2a=A2ASettings(enabled=True),
                acp=AcpSettings(enabled=False, peers=[]),
            )
        }
    )
    state = build_gateway_state(
        config=config,
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    _, open_key = issue_api_key(
        state.key_store, project_id="project-test", name="a2a-open"
    )
    _, narrow_key = issue_api_key(
        state.key_store,
        project_id="project-test",
        name="a2a-narrow",
        allowed_models=("only-this-model",),
    )
    return state, open_key, narrow_key


class _Server:
    """uvicorn on a real port, in a thread, with a clean shutdown."""

    def __init__(self, app: Any, port: int) -> None:
        self._config = uvicorn.Config(
            app, host="127.0.0.1", port=port, log_level="error"
        )
        self._server = uvicorn.Server(self._config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> _Server:
        self._thread.start()
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if self._server.started:
                return self
            time.sleep(0.02)
        raise RuntimeError("uvicorn did not start within 15s")

    def __exit__(self, *exc: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10.0)


def main() -> int:
    state, open_key, narrow_key = _build()
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))

    with _Server(create_app(state=state), port):
        with httpx.Client(base_url=base, timeout=10.0) as http:
            # 1. The card is reachable unauthenticated, as A2A requires.
            card = http.get("/.well-known/agent.json")
            check(
                "agent card over TCP",
                card.status_code == 200 and card.json().get("name") == "sabiroute",
                f"status={card.status_code}",
            )
            models = card.json().get("skills", [{}])[0].get("models", [])
            check(
                "card advertises registry models",
                models == sorted(d.name for d in state.registry),
                f"models={models}",
            )

            # 2. Submit a task with a real key.
            auth = {"Authorization": f"Bearer {open_key}"}
            submitted = http.post(
                "/a2a/tasks",
                headers=auth,
                json={"model": "primary", "input": {"prompt": "hello"}},
            )
            body = submitted.json() if submitted.status_code == 200 else {}
            task_id = body.get("id", "")
            check(
                "submit task over TCP",
                submitted.status_code == 200 and bool(task_id),
                f"status={submitted.status_code} state={body.get('state')}",
            )

            # 2b. Acceptance line 46: the task settles, it does not park.
            check(
                "task settles to completed",
                body.get("state") == "completed",
                f"state={body.get('state')}",
            )

            # 3. Poll it back by id, and the result is there.
            fetched = http.get(f"/a2a/tasks/{task_id}", headers=auth)
            polled = fetched.json() if fetched.status_code == 200 else {}
            check(
                "poll task by id",
                fetched.status_code == 200 and polled.get("id") == task_id,
                f"status={fetched.status_code}",
            )
            check(
                "polled task carries a result",
                polled.get("state") == "completed"
                and isinstance(polled.get("result"), dict),
                f"state={polled.get('state')}",
            )

            # 4. An unknown task is a 404, not a 500.
            missing = http.get("/a2a/tasks/deadbeef", headers=auth)
            check(
                "unknown task is 404",
                missing.status_code == 404,
                f"status={missing.status_code}",
            )

            # 5. No key is a 401.
            anon = http.post(
                "/a2a/tasks", json={"model": "primary", "input": {}}
            )
            check(
                "unauthenticated submit refused",
                anon.status_code in (401, 403),
                f"status={anon.status_code}",
            )

            # 6. D-15-B: the key's allowlist still binds over the wire.
            narrow = http.post(
                "/a2a/tasks",
                headers={"Authorization": f"Bearer {narrow_key}"},
                json={"model": "primary", "input": {}},
            )
            check(
                "allowlist binds on A2A",
                narrow.status_code == 403,
                f"status={narrow.status_code}",
            )

            # 7. A body cannot smuggle an address in.
            extra = http.post(
                "/a2a/tasks",
                headers=auth,
                json={"model": "primary", "input": {}, "url": "http://evil"},
            )
            check(
                "extra fields rejected",
                extra.status_code == 422,
                f"status={extra.status_code}",
            )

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
