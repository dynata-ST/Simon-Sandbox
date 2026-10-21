# Changelog — ddt-review_session_A_v4.01

## [4.01] — 2026-10-21

**Authoring-convention additions only — no structural changes.** This
version does not change the two-session split, the handoff/checkpoint
mechanism, the step sequence, or any other structural aspect of v4.00. It
adds manifest-authoring conventions driven by ATHENA v2.2.1 engine
changes, and genericizes several worked examples that had referenced
specific past projects/variables by name.

**New manifest-authoring conventions (ATHENA v2.2.1):**
- `routing_gates[].gate_values` and `value_subset_constraints[].allowed_values`
  must always be explicit code lists, never range/hyphen notation (e.g.
  `[3, 4, 5]`, not `"3-5"`). The engine now auto-expands a range string at
  both locations and logs a warning when it does, but manifests should not
  rely on that auto-correction.
- `block_classification[].recommendation` gains a `no_action` value for
  reviewed-and-cleared findings that require no grouping action.
  `keep_merged`/`co_donation_unit` are "grouping" recommendations (they
  physically merge the listed variables into one donation block);
  `split`/`split_with_sequence_group`/`no_action` are informational only.
  Do not use `keep_merged` as a documentation-only "no action needed"
  annotation — it will force an unintended merge.
- `block_classification[].block_id` must be unique across "grouping"
  entries with different variable sets — the engine now raises a hard
  error at manifest-load time if it finds a collision, rather than
  silently picking one variable set.
- Two new named `value_subset_constraints` authoring patterns: "multi-source
  union" (one entry per source_question sharing a constrained_question,
  rather than combining sources into one entry — the engine unions all
  matching entries' allowed-sets automatically) and "scalar
  pull-from-multiselect" (a single scalar question constrained to a
  respondent's own prior multi-select choices — no special
  block_classification action needed, the post-donation null guard
  handles it automatically). A known engine limitation is flagged for the
  multi-source case: `validate()`'s defect-rate report still checks each
  source independently, so a satisfied multi-source constraint can still
  show a non-zero violation count.
- Segment-pin note: if a routing/derived gate variable is also a segment
  pin, keep its routing_gates/derived_gates entry — do not remove it.
  ATHENA v2.2.1+ correctly reads the pinned value directly for both
  outcome/control and reconstruct variables when resolving the gate.

**Genericized worked examples.** Several "Observed in practice" notes
previously cited a specific past project and its real variable names as
if describing a reference pattern. These have been rewritten as
anonymized illustrations of the underlying failure mode or principle —
the lesson is retained, but the specific numbers/variable names are
removed so they are not mistaken for a template to replicate on an
unrelated survey. This includes the Type 5b per-index block-sizing note
in the `block_classification` schema, which is now explicitly labeled
hypothetical/illustrative rather than a fixed block-size rule, per
explicit correction: block granularity is an empirical, per-survey
question that depends on that project's own battery architecture and
donor pool, not a number to carry over from a prior project.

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
