# Changelog — ddt-review_session_A_v4.00

## [4.00] — 2026-10-20

**Major change: workflow split into two sessions.** Prior versions
(`ddt-review_v_3.XX`) ran the full Steps 0-14 workflow in a single session.
Starting at 4.00, the workflow is split into two independently-invoked
skills:

- **`ddt-review_session_A_v4.00`** (this skill) — Steps 0-4i: input
  discovery, type review, plumbing exclusion, profiling identification,
  escape codes, spec presence audit, gate detection, secondary-gating
  check, reconstruction rules, deterministic recode/collapse detection.
- **`ddt-review_session_B_v4.00`** (companion skill) — Steps 5-14: parallel
  loop detection, block/gate-conflict detection, sequence groups, baseline
  defaults, `flagged_for_review` population, gold datamap validation/save,
  routing manifest production, summarize, human review guidance, report,
  self-review.

**Why:** the full single-session workflow had grown long enough that a
single conversation could run into context/length limits partway through a
run, with no clean resumption point other than the existing
intra-session `save_step_checkpoint()`/`_resume_state_<project>.json`
mechanism (which is scoped to a single session being interrupted, not to a
deliberate, planned two-part run). Splitting into two sessions with an
explicit, validated handoff file lets each half run in a fresh context
while guaranteeing Session B starts from a known-good, fully-audited state.

**New handoff mechanism** (`ddt_review_toolkit.py`):
- `write_handoff(project, work_dir, gold_datamap_path, evidence_ledger_path,
  step_log_path, open_items, session_a_summary, extra=None)` — called once,
  at the very end of Session A, after Step 4i and a passing
  `run_completion_audit()`. Validates that all referenced paths exist on
  disk, writes `work/_handoff_<project>.json`. In Session A,
  `gold_datamap_path` points at the Step-4i intermediate checkpoint (NOT a
  validated gold datamap — Session B produces that at its own Step 9).
- `load_handoff(handoff_path, read_datamap_csv_fn=None)` — the first call
  Session B makes. Validates required keys, loads the datamap and the
  restored `EvidenceLedger`, returns both plus all handoff metadata.
- The handoff file is explicitly **not** the same mechanism as the existing
  `save_step_checkpoint()`/`load_resume_state()` intra-session checkpoint
  pair — checkpoints are scratch state for recovering from an interrupted
  single-session run; the handoff is a deliberate, validated, one-time
  inter-session export.

**Carried forward unchanged from v3.24:** `save_step_checkpoint()` /
`load_resume_state()` (intra-session checkpointing after every step),
`decipher-patterns.md`, `headers.txt`.

**Drafting note:** two inconsistencies were caught and corrected before
this version was finalized: (1) an earlier draft had Session A's handoff
step depending on "Step 9/13" being complete, which are actually owned by
Session B — the handoff section and `write_handoff()` docstring were
corrected to clarify Session A produces only an intermediate, non-gold
checkpoint; (2) an earlier draft's example call used an invalid Python
keyword argument (`Session A_summary`, containing a space) — corrected to
`session_a_summary` throughout (signature, required-keys constant, call
site).
