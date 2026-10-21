# Changelog — ddt-review_session_B_v4.00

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
