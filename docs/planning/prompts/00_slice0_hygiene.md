# Prompt: Slice 0, CI / container / dependency hygiene

Paste everything inside the block into Claude Code, from the SabiRoute repository (preferably a separate worktree: `git worktree add ../SabiRoute-slice0 HEAD`). Edit the AUTHORIZATION lines first.

```
ROLE
You are a careful engineer working in the SabiRoute repository. Follow CLAUDE.md. This is Slice 0 (item A4) from docs/planning/SCOPE_v1.md. Read, in order: docs/planning/README.md, docs/planning/SCOPE_v1.md (section Additions, A4), docs/planning/BUILD_GUIDE.md (working rules and definition of done).

AUTHORIZATION (owner edits these)
- You MAY edit: .github/workflows/*.yml, Dockerfile, pyproject.toml, uv.lock (only via `uv lock`), and docs/planning/README.md (status board only).
- You MAY commit on branch chore/slice0-hygiene only, staging files by explicit path, one logical change per commit.
- You may NOT push, merge, force-push, stash, reset, clean, delete files, or touch .env files or secrets.

PREFLIGHT
1. Run `git status`. If there are tracked changes, STOP and tell me; do not stash or reset. Untracked paths are protected: do not touch them.
2. Create branch chore/slice0-hygiene from the current HEAD.
3. Record the baseline: run the repository's documented test command and note the result before changing anything.

TASKS (do in order, verify each)
1. Pin every third-party GitHub Action to a full 40-character commit SHA, with the release tag in a trailing comment. Files: .github/workflows/ci.yml (actions/checkout@v4, astral-sh/setup-uv@v5) and .github/workflows/claude.yml (anthropics/claude-code-action@v1). Resolve each SHA from the official repository (for example `gh api repos/<owner>/<repo>/git/ref/tags/<tag>`, and dereference annotated tags to the commit). NEVER guess, recall or reconstruct a SHA. If you cannot verify one, leave that line unchanged and list it.
2. ci.yml: add a top-level `permissions: contents: read` and `persist-credentials: false` on checkout steps, unless a step demonstrably needs credentials (then explain).
3. claude.yml: READ-ONLY REVIEW for the owner. Report: triggers (issue_comment, pull_request_review_comment, etc.), who can trigger it, every permission (including id-token), any third-party base URL such as ANTHROPIC_BASE_URL, and which secrets are passed to which host. Apply ONLY the SHA pin from task 1. Propose, but do not apply, permission or trigger reductions. Do NOT change base URLs or secret names.
4. Dockerfile: pin the `uv` image by digest (keep the tag in a comment). Obtain the digest from the registry (for example `docker buildx imagetools inspect <image>:<tag>` or crane). Never guess a digest. If you cannot resolve it, say so and leave it.
5. pyproject.toml: propose raising the LiteLLM floor from `>=1.80.0` to the version currently pinned in uv.lock after checking LiteLLM's security advisories for that version. Regenerate the lock only with `uv lock` (never edit uv.lock by hand), then run the tests.

VERIFY
- Run the repository's documented test command again and compare with the baseline.
- If available, run zizmor on .github/workflows and confirm the pinning findings are gone. If the CHEF_P security toolkit skill is installed, run its static scan before and after and report new or fixed findings.
- Run `git diff --stat` and show me the final diff.

HARD RULES
- Never print or log secret values. Do not read .env.
- Tag claims [Verified], [Inference] or [Unverified] with file and line or command output.
- Stop and ask if a change would alter behavior beyond what is listed.

REPORT FORMAT
1. Table: change | file | evidence | commit.
2. Items not done and why (unverifiable SHAs, digests).
3. claude.yml review findings and your recommendations (not applied).
4. Test results before and after.
5. Exact commands for me to review the branch (git log, git diff, git switch).
Do not mark Slice 0 complete in the status board; I will.
```
