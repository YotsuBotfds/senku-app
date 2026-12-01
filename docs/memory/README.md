# Durable context index

Existing notes stay where they are; this page points at the entry points. [`AGENTS.md`](../../AGENTS.md) "Start Here" links the lane indexes (guide, Android, swarm).

## Status and queue
- [`notes/AGENT_OPERATING_CONTEXT.md`](../../notes/AGENT_OPERATING_CONTEXT.md) — read at session start: runtime baseline, validation lanes, CI posture.
- [`notes/ACTIVE_WORK_TRACKER_20260426.md`](../../notes/ACTIVE_WORK_TRACKER_20260426.md) — read before treating anything in `notes/dispatch/` as active work.
- [`notes/STABILIZATION_CHECKPOINT_20260501.md`](../../notes/STABILIZATION_CHECKPOINT_20260501.md) — read for the most recent checkpoint head and scope.
- [`notes/LATEST_ANDROID_PROOFS.md`](../../notes/LATEST_ANDROID_PROOFS.md) — read before claiming an Android head is proofed.
- [`notes/dispatch/README.md`](../../notes/dispatch/README.md) — read before opening or editing a dispatch slice.

## Decisions
- [`notes/RAG_SCHEMA_VECTOR_RELEASE_OPS_ADR_20260425.md`](../../notes/RAG_SCHEMA_VECTOR_RELEASE_OPS_ADR_20260425.md) — read before changing pack schema, vector indexes or high-liability guide metadata.
- [`notes/ANDROID_REVIEWED_CARD_EXPOSURE_POLICY_DECISION_20260425.md`](../../notes/ANDROID_REVIEWED_CARD_EXPOSURE_POLICY_DECISION_20260425.md) — read before exposing reviewed-card runtime answers to users.
- [`uiplanning/DECISIONS.md`](../../uiplanning/DECISIONS.md) — read for the open mobile UI decisions; [`uiplanning/CURRENT_STATE.md`](../../uiplanning/CURRENT_STATE.md) is the 2026-04-13 UI baseline.

## Validation
- [`TESTING_METHODOLOGY.md`](../../TESTING_METHODOLOGY.md) — read before choosing a validation tier or prompt suite.
- [`android-app/README.md`](../../android-app/README.md) — read before an Android build, install or device run.

## Handoffs
- `notes/PLANNER_HANDOFF_*.md` and `notes/handoffs/` — read when resuming a planner thread; the newest date wins.

## Gotchas
- GitHub Actions workflows are meant to be manual-only, and this clone tracks no `.github/workflows/` (evidence: `notes/AGENT_OPERATING_CONTEXT.md`, `.github/`). verified 2026-12-01
- `artifacts/` is gitignored, so bench output never ships in a clone; only `artifacts/mocks/` and the already-tracked `artifacts/prompts/` are in git. Bench links in notes only resolve on a machine that produced them (evidence: `.gitignore`, `git ls-files artifacts`). verified 2026-12-01
- `CLAUDE.md` is gitignored at any depth (evidence: `.gitignore`, commit `52934c1e`). verified 2026-12-01
