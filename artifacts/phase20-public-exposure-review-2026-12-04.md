# Phase 20: public-exposure review

Date: 2026-12-04
Owner decision: **reviewed and declined** - no public bind ("I approve your six recommendations").
Reviewer: desk, at the owner's instruction. Owner remains the only party who can
approve a public bind later.

## What the phase asks for

Phase 20 requires a review before the service is exposed to the public internet.
The obligation is the decision plus its evidence, not a public URL. This file is
that record.

## Current exposure, as observed (VERIFIED BY RUNTIME)

```
$ tailscale serve status
https://macbook-pro-1.tail31754a.ts.net (tailnet only)
|-- / proxy http://127.0.0.1:8000
```

- The gateway is bound to **loopback only** (`127.0.0.1:8000`) and reached
  externally through `tailscale serve`, which is configured **tailnet only**.
- The node is `macbook-pro-1.tail31754a.ts.net`, tagged `tag:sabiroute` in
  `tail31754a.ts.net`, with the serve ACL narrowed to one source (the dormant
  Android device).
- No public DNS record, no public listener, no `0.0.0.0` bind.

## The decision

**Do not expose publicly.** Keep tailnet-only.

## Why (the tradeoffs that decided it)

| | |
|---|---|
| Against exposing | The service holds admin API keys, an encrypted API-key store and budget reservations. Public exposure moves it from "reachable by one named device" to "reachable by the internet", and Phase 17's last two items - credential rotation and the external penetration test - are still open. Exposing before both are closed would be exposing a surface that has not been adversarially tested, with credentials the owner already knows are stale |
| For exposing | Remote access without the Tailscale client; third-party callbacks (a webhook provider) cannot reach a tailnet address, so any future integration needs an ingress |
| Why the cost wins today | The only consumer is a dormant Android device. There is no current requirement that a public URL satisfies, so the cost is theoretical while the risk is concrete |
| What would change the answer | A concrete integration that must be reachable by a third party, *and* the credential rotation done, *and* the pen test complete. All three, not any one |

## What remains open, and stays open

Phase 17's credential rotation and external penetration test are the two items
that a public bind would depend on. Neither is done. This review does not
substitute for them and does not close them; it only closes the *exposure
question* for the current tailnet-only posture.

Also unchanged: `training_authorized` stays false, and nothing here authorises
serving untrusted third-party traffic.

## Re-opening this decision

If the posture changes - a public listener, a wider ACL, a new ingress, a
Cloudflare tunnel, or any `0.0.0.0` bind - this review must be redone first,
against the state of Phase 17 at that time. The trigger is the change in
posture, not a date.
