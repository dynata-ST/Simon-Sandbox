# Changelog — ddt-review_session_B_v4.01

## [4.01] — 2026-10-21

**Authoring-convention additions only — no structural changes.** This
version does not change the handoff/checkpoint mechanism, the step
sequence, or any other structural aspect of v4.00. It mirrors
`ddt-review_session_A_v4.01`'s manifest-authoring conventions (both
sessions share a duplicated copy of the Routing manifest JSON schema
reference), and genericizes Session B's own worked examples that had
referenced specific past projects/variables by name.

**New manifest-authoring conventions (ATHENA v2.2.1) — same as Session A:**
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
  outcome/control and reconstruct variables when resolving the gate. This
  is added alongside (and explicitly distinguished from) Session B's
  existing v2.1.0+ pinned-group-member donor-eligibility note, which is a
  separate mechanism.

**Genericized worked examples.** Several "Observed in practice" notes and
worked examples previously cited a specific past project and its real
variable names/statistics as if describing a reference pattern —
including the Step 5 parallel-attribute-family detector worked example
(the 0-vs-3-cluster discrepancy and the hardcoded-stem-list anti-pattern),
three Type 1/Type 4a batch pre-screen statistics notes, and the Step 13
completion-audit cross-reference to the Step 3 multi-escape-code failure
mode. These have been rewritten as anonymized illustrations of the
underlying failure mode or principle — the lesson is retained, but the
specific numbers/variable names are removed so they are not mistaken for
a template to replicate on an unrelated survey.

## [4.00] — 2026-10-20

**Major change: workflow split into two sessions.** This skill is the
second half of the workflow previously run end-to-end as a single
`ddt-review_v_3.XX` skill. See `ddt-review_session_A_v4.00`'s CHANGELOG
for the full rationale.

- **`ddt-review_session_A_v4.00`** (companion skill) — Steps 0-4i.
- **`ddt-review_session_B_v4.00`** (this skill) — Steps 5-14: parallel loop
  detection, block structure/gate-conflict detection, sequence groups,
  question-group baseline default, populate `flagged_for_review`, validate
  and save the enriched (gold) datamap, produce the routing manifest JSON,
  summarize, human review guidance, write report, post-write self-review.

**Required first action:** `load_handoff(handoff_path, read_datamap_csv_fn=...)`
— the analyst supplies the `work/_handoff_<project>.json` path printed at
the end of the Session A run. This loads the intermediate datamap (typed,
roles assigned, gate_roles confirmed, reconstruction rules authored through
Step 4i), the restored `EvidenceLedger`, and the open-items list. Session B
must not proceed without it, and must not look for or use Session A's
intra-session checkpoint files (`_checkpoint_<project>/`,
`_resume_state_<project>.json`) — those are a separate, session-local
recovery mechanism and are not part of the handoff contract.

**Carried forward unchanged from v3.24:** `save_step_checkpoint()` /
`load_resume_state()` (intra-session checkpointing after every step within
Session B's own run, independent of Session A's).
