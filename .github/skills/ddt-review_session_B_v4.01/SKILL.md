---
name: ddt-review_session_B_v4.01
description: >
  SESSION 2 of 2. Continues from Session A handoff. Runs Steps 5-14. Extends ddt-review's
  Pass 2 datamap review with routing/gating detection, donation-block
  conflict analysis, parallel-loop and sequence-group detection, and
  reconstruction-rule authoring. Produces an enriched gold datamap (with
  gate_role, reconstruction_rule, and flagged_for_review columns) and a
  routing manifest JSON that ATHENA and TANGO both consume. Supersedes
  ddt-review for any project whose datamap or manifest will be handed to
  ATHENA. Trigger: "ddt review v2", "ddt review v3", "gate review", "routing manifest",
  "ATHENA prep", "pre-synthesis review", "gating review", "block conflict
  review".
allowed-tools:
  - Bash(uv run *)
  - Bash(find *)
  - Bash(ls *)
  - Read
  - Edit
  - Glob
  - Grep
---

**Do not rush or take shortcuts. Run this skill exactly as written, every
step, in order.** Efficiency means working without wasted motion — it never
means skipping a check, abbreviating a required registration, dismissing a
candidate finding on the basis of plausibility instead of the documented
test, or treating elapsed time as a reason to cut a step short. If a step
produces candidates or flags, every one of them must be run through to its
required disposition (registration, `flagged_for_review`, or explicit
rejection with evidence) before moving on — noting a finding in printed
output is not a substitute for completing the step.

**Re-read this file's actual text for each step before writing code for
it — do not work from a paraphrase, summary, or your recollection of an
earlier reading.** Treat every normative word in this document ("always",
"never", "must", "required") as a literal constraint on the code you are
about to write, not as background color. Drift happens when an agent
re-implements a step from memory instead of re-grounding in the literal
section text; re-reading is cheap, a silent deviation is not.

**Never silently substitute a different approach than this file
specifies, even one that looks equivalent.** If your draft code loads
data with a different function, applies a different fallback, writes to
a different path, or otherwise does something other than what this file
says for that step, stop and reconcile the discrepancy explicitly —
either correct the code to match this file, or, if you believe this
file's instruction is actually wrong for this project, say so to the
user before proceeding. Do not quietly pick the alternative because it
seems like it should produce the same result; confirm it, or follow the
written instruction.

**Prefer a runtime assertion over a prose reminder wherever a rule can be
checked in code.** A sentence in this document can be forgotten mid-run;
an `assert` fails loudly and cannot be. Where a step below includes a
concrete check (e.g. Step 9's round-trip verification), implement it as
code, not as a step you promise yourself to remember.

**When a completeness gate, detector, or `run_completion_audit()` check
fails, fix the root cause — never hardcode specific variable names,
stems, or values as a fallback so the check passes regardless of what
the underlying detector actually finds.** A detector exists to make a
finding verifiable from the data itself; patching a failure by listing
known variable names (e.g. matching on literal stem prefixes so a
disposition is applied unconditionally, independent of what the live
call returned) defeats that purpose and will silently miss a real gap
the next time this project's data changes. If a detector or audit
produces an unexpected result (including "0 hits" where some are
expected) and the reason is not understood, stop and investigate the
actual discrepancy — e.g. instrument and compare the datamap's state at
the call point against a state where the expected result occurs — before
writing any code that routes around it. Report an unresolved failure to
the user rather than adding a workaround to suppress it.

**Every disposition this skill records must be traceable to the specific
detector/audit call that produced it.** Where a step names a `detect_*`/
`find_*`/`scan_*` helper as the required source of candidates, the code
that dispositions variables for that step must read its result from that
call's actual return value in the same run — never from a literal list
of variable names, stems, or values written into the script by hand,
even temporarily "to match what the detector should find." A disposition
block with no traceable call feeding it is itself evidence of the
workaround the rule above prohibits, independent of whether the final
numbers look plausible; flag it as such if you find one, including in
your own draft code.

**Execute every step exactly as written, literally and in the stated
order; do not merge, skip, reorder, or silently "optimize" steps.** If a
step cannot be completed as written — a required helper is unavailable,
an input is missing, a result is not understood — stop at that step and
report precisely which step failed and why, rather than improvising a
substitute and continuing as if the step had succeeded.

Review and refine a datamap **and** produce a routing manifest for the
ATHENA–TANGO pipeline. This skill is the v2 successor to `ddt-review`: it
performs everything the v1 Pass 2 review did (type review, role review,
escape-code detection, question-group defaulting) and adds the analysis
ATHENA needs to synthesise complex, branching, multi-loop surveys safely —
gate detection, parallel-loop detection, donation-block conflict detection,
and reconstruction-rule authoring — packaged as two artifacts:

1. **An enriched (gold) datamap CSV** — same columns as a v1 gold datamap,
   plus `gate_role`, `reconstruction_rule`, `reasoning`, `flagged_for_review`,
   and `flagged_review_note`.
2. **A routing manifest JSON** — six sections ATHENA reads at synthesis
   start-up: `routing_gates`, `derived_gates`, `loop_instances`,
   `sequence_groups`, `block_classification`, `value_subset_constraints`.

Do not modify the original `ddt-review` skill — it remains available for
simple projects that do not need routing/gating analysis. This skill lives
in its own folder and is a full, self-contained replacement workflow for
projects headed to ATHENA.

**Never hardcode example variable names from any one project into your
reasoning.** Every signal described below (naming pattern, null-pattern
test, correlation threshold) is a *method*, not a fact about a specific
survey. Apply it fresh to whatever variables the current project actually
has.

## Reusable automation helpers

`scripts/ddt_review_toolkit.py` (in this skill folder) is a small,
project-agnostic helper library for the mechanical parts of this workflow:
stamping `reasoning`/`gate_role`/`reconstruction_rule` onto datamap rows,
running the Step 4f vectorized gate pre-screen, the Step 4g
null-pattern-vs-value-input test (`classify_mirror_vs_gate`), a generic
candidate-gate confirmation helper (`confirm_gate`), a generic tiered
priority-slot reconstruction helper (`assign_priority_slots`), spec-text
derivation-passage search, escape-code scanning, and Step 9/10
validate+save+manifest-assembly helpers.

It also re-exports the reusable batch candidate-generators that speed up
the slowest manual passes without changing their evidentiary standard:
`tango.prep.type_candidates.detect_type_reclassification_candidates()` for
Step 3 narrowing, plus `tango.corr.value_gates.flag_type5a_block_fragmentation()`,
`detect_value_subset_candidates()`, and
`detect_respondent_specific_item_candidates()` for the Step 6 Type 3/5a/5b
candidate list. These narrow *what* to inspect first; they never replace
the manual confirmation the skill still requires.

It also re-exports four modules that mechanize the four *mandatory
evidence records* this skill requires (Step 4g gate-role, Step 4f
reconstruction self-test, Step 5 Tier 3 identity scan, mechanism-
confidence precursor scan), so those records are generated from an
actual test/scan run against the real data instead of hand-typed:
`run_gate_role_check()` (`tango.corr.gate_role_scan`),
`run_reconstruction_check()` (`tango.corr.reconstruction_check`),
`run_identity_tier3_scan()` (`tango.prep.identity_scan`), and the
`ledger=` argument on `run_precursor_scan()`, all logging into a shared
`EvidenceLedger` (`tango.corr.evidence_log`) rather than four separately
hand-written notes. See the individual steps below for how each is used
and what each still leaves to manual judgment — none of these replace
the underlying classification decision, only the paperwork of proving it
was made correctly.

**v3.18 additions** (see CHANGELOG.md for the full incident write-up):
- `T.HELPER_MATURITY` / `T.get_helper_maturity()` / `T.maturity_summary()`
  — a per-function maturity-tag registry replacing the single whole-module,
  date-stamped caution prior versions carried. Check a helper's entry
  before trusting its output uncritically; `run_completion_audit(helpers_used=...)`
  surfaces this automatically for whatever helpers a run actually used.
- `run_completion_audit()` gained: a Step 3 type-reclassification
  completeness re-scan (`ledger`-independent — catches the multi-escape-code
  failure mode even if a future bug reintroduces it), an `EvidenceLedger`
  completeness gate (`ledger=`/`ledger_required_keys=`) that hard-fails on
  any mandated evidence key with no logged record, ledger disk-persistence
  (`ledger_save_path=`), and a flagged-row/report cross-check (`report_text=`).
- `T.check_flagged_in_report(dm, report_text)` — standalone version of the
  flagged-row/report cross-check, callable on its own.
- `tango.prep.identity_scan.build_cross_slot_comparison_table()` (re-exported
  here too) — a non-authoritative helper that mechanizes the agreement-rate
  arithmetic for Tier 3 identity-variable step 3 ("does X's value for slot N
  predict that slot N's battery matches object N elsewhere in the data?")
  once you supply which battery/reference column pair should agree per
  slot; it still does not decide which columns those are or resolve the
  candidate for you.

**v3.19 addition:** Step 14, a mandatory post-write self-review. Unlike
`run_completion_audit()` (a fixed, mechanical gate run against the
in-memory draft before the Step 13 report is saved), Step 14 re-opens the
report and `EvidenceLedger` fresh from disk *after* they are written,
cross-checks their claims against the gold datamap/manifest, and requires
fixing — not merely flagging — any discrepancy found. See Step 14 below.

It contains **zero hardcoded project-specific variable/question names** by
design, and must stay that way — every function takes the relevant
column/qid names as arguments. Import it from a per-project analysis script
(kept in that project's own work directory, not in this skill folder); do
the actual classification/gate-tracing reasoning fresh each run against
that project's own data/spec, then call these helpers to do the
repetitive mechanical work. Do not paste a prior project's qid lists,
vendor code maps, or manifest entries into this toolkit file — those are
findings that belong in that project's own output, never in the shared
tool.

---

# Reference

## Inputs

| Input | Required? | Notes |
|---|---|---|
| Survey data (.csv) | **Always present** | The respondent-level data. Silver preferred over bronze. |
| Datamap (.csv) | **Always present** | The input datamap to enrich. May be raw, typed, or already role-assigned. This skill always produces a second, gold datamap as output — so there are always two datamap artifacts in play: the one you load, and the one you write. |
| Survey specification (.txt/.docx/.xlsx/.md) | **Optional** | The questionnaire export with routing/derivation language ("SHOW IF...", "Base:...", "PROGRAMMER NOTE..."). Its presence or absence changes what you can detect with high confidence — see "Behavior with and without a survey spec" below. Never assume one exists; always check. |

### Locating inputs when a path isn't given

Don't ask the user to type file paths if they can be found by convention.
Project artifacts live in that project's `work/` directory
(`.../projects/<project_name>/work/`), timestamped in their filenames
(`silver_datamap_<project>_<YYYYMMDDHHMMSS>.csv`,
`silver_survey_data_<project>_<timestamp>.csv`,
`survey_spec_<project>.txt`). When more than one timestamped candidate
exists for the same artifact type, use the **most recently modified
file** as "the one just created" unless the user names a different
project or an explicit path. If it's ambiguous which *project* is meant,
resolve that first (e.g. most recent by date embedded in the project
folder name) — only ask the user when two candidates are genuinely
equally plausible (e.g. two files with the same timestamp).

**Always state which file(s) you selected before proceeding** — e.g. "Using
`silver_datamap_<project>_<timestamp>.csv` (most recently modified) and
`silver_survey_data_<project>_<timestamp>.csv`" — so the user can confirm
or override the choice before analysis begins, rather than discovering it
only from the output filename afterward.

**Read all inputs before doing anything else**, and keep re-checking them
throughout the review. Every classification and gate-detection decision in
this workflow must be **triangulated across as many of the three sources as
are available**:

1. **The data itself** — null-pattern crosstabs, value correlations,
   collision/violation rates, progressive null counts.
2. **The datamap's own labels** — `question_title`, `variable_label`,
   `answer_label` wording often reveals derivation or gating intent even
   with no spec at all (e.g. a label that says "computed from..." or a
   title that repeats verbatim across a `_1/_2/_3`-style variable family).
3. **The survey specification, if provided** — the most authoritative
   source for exact routing and derivation rules.

Never rely on a single source when more are available. When the spec is
missing, rely on data + datamap labels together, and mark lower-confidence
findings `flagged_for_review` rather than asserting them outright.

**This review has no time-pressure constraint, and label-derived shortcuts
must not become a substitute for data validation.** A self-documenting
label (e.g. "Set X to ... if ...", "You indicated that...", "[pipe:
...]") is a fast way to *generate a candidate* and prioritize what to
check first — it is never sufficient on its own to finalize a gate,
derived variable, or reconstruction rule. Confirm every such candidate
against the actual data (crosstab the claimed source/condition against
the claimed dependent variable or derived flag; check for exact or
near-exact agreement, not just plausibility) before recording it. Do not
skip, shortcut, or batch-approve this confirmation step to save time —
thoroughness takes priority over speed on every pass of this workflow.

### Behavior with and without a survey spec

| Detection task | With spec | Without spec |
|---|---|---|
| Type 1/2/3 gate conflicts | Confirmed via routing text + null-pattern crosstabs | Fully detectable from data + datamap alone (null-pattern phi correlation); spec only resolves ambiguous edge cases |
| Type 4 (intra-block heterogeneity) | Spec confirms *why* a constraint exists | Fully detectable from data alone — collision-vs-chance and correlation tests need no spec |
| Type 5a (cross-block derived-gate) | **Primary method** — read the derivation formula, list every source variable and its block | **No data-only method can recover the formula.** Use the statistical fallback (Step 6d) to surface a *candidate* pair with quantified confidence; document as harm-reduction, never as proof, and always `flagged_for_review` |
| Type 5b (cross-block value-subset) | **Primary method** — read the "show only items selected in..." restriction | Use the containment fallback (Step 6d) — check whether nearly all respondents' answers to the candidate constrained question are contained in their own selections on a candidate source question |
| Presence audit (hidden variables missing from the datamap entirely) | Required and only possible with a spec — extract every variable name referenced in routing/derivation language and confirm it's in the datamap | Skip — cannot be performed without spec text to scan; note in the summary that this check did not run |

## Datamap schema

| Column | Status | Notes |
|---|---|---|
| `question_id`, `question_type`, `variable_id`, `question_title`, `variable_label`, `answer_code`, `answer_label` | v1, unchanged | Source columns |
| `ddt_type` | v1, unchanged | 9 valid values — see below |
| `ddt_role` | v1, **extended to 5 values** | Adds `reconstruct` |
| `scale_exclude`, `dk_code` | v1, unchanged | Escape-code handling on `ordinal`/`rating` variables |
| `question_group` | v1, **semantics broadened** | May now reference a named sub-item subset of a question (e.g. a single row/column of a grid) rather than only a whole `question_id`, when block-conflict analysis (Step 6) determines a sub-item must split from, or stay linked independently of, its siblings |
| `gate_role` | **New** | Independent of `ddt_role`. Values: `none` / `routing_gate` / `derived_gate`. See role model below. |
| `reconstruction_rule` | **New** | Populated for every variable with `ddt_role == reconstruct`. Plain-English rule + Python expression + source variable(s). |
| `reasoning` | **New** | Why this variable's role/gate_role/question_group differs from the input datamap, or from what a naive reading would suggest. Required for every changed value. |
| `flagged_for_review` | **New** | `TRUE` / blank. Marks any row where you are not confident in the classification, gate, rule, or block assignment. |
| `flagged_review_note` | **New** | Required whenever `flagged_for_review == TRUE`. Plain text: what you found, your best guess, and the specific question the user must answer to confirm. |

## Valid `ddt_type` values (unchanged from v1 — never invent others)

`numeric`, `ordinal`, `categorical`, `binary`, `rating`, `multi_select`,
`ranking`, `text`, `datetime`.

## Role model — two columns, not four categories

Two independent columns hold everything the ATHENA–TANGO pipeline needs.
This reconciles the "four-category" classification language you will see
in ATHENA-facing material (Outcome, Gate-only, Reconstruct, Exclude) with
the datamap's actual two-column implementation — **use the two columns
below; the four-category names are a description of intent, not a literal
value to write anywhere.**

**`ddt_role`** (5 values): `profiling`, `outcome`, `excluded`, `identifier`,
`reconstruct`.

**`gate_role`** (3 values, independent column): `none`, `routing_gate`,
`derived_gate`.

**Hard constraint:** `gate_role == 'derived_gate'` requires
`ddt_role` in `{'reconstruct', 'outcome'}` — `reconstruct` when the
value is recoverable via an inline rule (or is a cross-block derivation
that must stay consistent with a different donation block), `outcome`
when it is an unrecoverable *within-block* derived value that must
instead be populated by direct donation (see the `reconstruct`
requirement note below). Validate this with
`tango.prep.roles_v2.validate_gate_roles()` before saving — do not hand-roll
this check.

| Four-category concept | `ddt_role` | `gate_role` | Meaning |
|---|---|---|---|
| Outcome / Profile | `outcome` or `profiling` | `none` | Genuine respondent answer. Synthesised by ATHENA, validated by TANGO against holdout. |
| Outcome that is *also* a real routing gate | `outcome` or `profiling` (unchanged) | `routing_gate` | A directly-answered question that gates other questions. Synthesised normally — do **not** move it to `reconstruct`. |
| Gate-only | `reconstruct` (recoverable/cross-block) or `outcome` (unrecoverable within-block) | `derived_gate` | A derived/computed variable ATHENA must read for eligibility but never synthesise directly from a real asked question. Must appear in the output with either a reconstructed value or a directly donated one. TANGO includes it in entropy/mutual-information analysis as a segment descriptor. |
| Reconstruct (non-gating) | `reconstruct` | `none` | A derived variable that must appear in the output for format compatibility only. TANGO validates the reconstruction rule, not the variable's distribution. |
| Exclude | `excluded` | `none` | Genuinely irrelevant to both systems: timestamps, QC flags, open-text, panel IDs, response timing, presentation order, programming/hidden plumbing. |
| Identifier | `identifier` | `none` | Respondent ID columns. |

**The key question for every variable currently `outcome` or `excluded`:**
even if it should not be synthesised, does ATHENA still need to see it for
eligibility, does it still need to appear in the output file, or does TANGO
still need it for guardrails? If yes to any of these, it belongs in
`reconstruct` (with the appropriate `gate_role`), not `excluded`.

**`reconstruct` requires the value to actually be reconstructable — being
computed/derived upstream is not sufficient on its own.** A variable's
value is reconstructable if (a) it is derivable via an inline Python
expression (Step 4h), or (b) even without a formula, it is a *within-block*
derived value whose correctness is preserved automatically because it is
donated together with the rest of its own natural donation block (e.g. a
loop slot identity variable — its value stays correct as long as the whole
parallel-loop block is copied from one donor, no formula required). Only a
genuinely *cross-block* derivation (Type 5a), whose correctness depends on
a relationship to a *different* block that may be donated from a different
donor, actually requires formula-based `reconstruct`/`Python:` recovery to
stay consistent.

**If a derived variable's rule is not expressible as an inline Python
expression and it is within-block (not a genuine cross-block Type 5a
case), do not leave it `reconstruct` with an "exact algorithm not fully
recoverable" note — reclassify it to `ddt_role = outcome` instead**, so it
is populated by direct donation. This is what makes ATHENA's Change 8A
(block-level identity pinning) and ordinary block donation able to supply
it a real, non-null value. Leaving it `reconstruct` when it cannot actually
be reconstructed produces the worst of both worlds: excluded from donation
(so Change 8A has nothing to pin) *and* unrecoverable by formula (so it is
permanently null) — strictly worse than simply donating it. This applies
most directly to loop slot identity variables (see Step 5), and to any
other within-block derived content variable. When you reclassify such a
variable to `outcome`, also re-check its `gate_role`: a slot identity
variable's own presence is not usually itself an eligibility gate (the
real gate is typically the upstream selection variable), so `gate_role`
should normally become/stay `none`. If a variable genuinely needs both
`gate_role == 'derived_gate'` and `ddt_role == 'outcome'` (i.e. it really
is the gate *and* must be donated because its formula is unrecoverable),
that combination is valid — `tango.prep.roles_v2.validate_gate_roles()`
accepts `ddt_role` in `{'reconstruct', 'outcome'}` for a `derived_gate`
row. Still set `flagged_for_review = TRUE` with a note explaining why
donation (not reconstruction) is how this particular derived gate gets
its value, since it is the less-common of the two valid combinations.

## Glossary

| Term | Definition |
|---|---|
| Donation block | The set of variables donated together from a single real respondent; all items in a block come from one donor. |
| Question block | A donation block defined by survey structure — all items belonging to the same question, sharing stem, scale, and routing. Gates always sit at the question level, so question blocks are never gate-conflicted on their own. |
| Conceptual donation block | A donation block defined by analytical intent — variables from *different* questions grouped because their joint distribution matters for the research purpose. This is where gate conflicts (Type 1/2/3) originate. |
| Gate / routing gate | A routing rule determining whether a respondent is shown a question. Manifests in the data as a null pattern. |
| Derived variable gate | A gate driven by a computed variable rather than a direct answer. Not itself a genuine respondent answer; excluded from donation but must remain visible to ATHENA. |
| Parallel loop | A question battery that is structurally identical, applied to different objects (e.g. one battery repeated per selected vendor/brand/product). |
| Sequence group | A set of blocks that should be donated *adjacently* in the sequential hot-deck ordering, preserving cross-question coherence via conditioning rather than co-donation. A lighter constraint than forcing one donor. |
| Co-donation unit | A stronger constraint than a sequence group: a set of items across one or more blocks that must be supplied by the *same* donor draw, because independent donation would fragment a shared derived gate or violate a hard structural rule. |
| Recommended block approach | **Question blocks as the base unit** (always gate-safe) + `sequence_groups`/co-donation-unit entries in the manifest to preserve cross-question coherence, rather than conceptual multi-question blocks that risk Type 1/2/3 conflicts. |

## Gate-conflict taxonomy

Two families of conflict exist. **Type 1/2/3** are about *routing* — items
grouped together that sit on different sides of a gate. **Type 4/5** are
about *substantive relatedness* — items with *identical* routing that are
nonetheless wrongly bundled, wrongly split, or silently linked through a
gate that spans more than one block. Type 4/5 checks only run **after**
Type 1/2/3 gate-safety has already been confirmed for a candidate block —
gate safety is a precondition for Type 4/5 analysis, not a substitute.

| Type | Root cause | Detect via | Symptom if unresolved |
|---|---|---|---|
| **1 — Mutually exclusive paths** | Items from different routing branches placed in one block | For every pair of items proposed in the same block: are they ever both non-null for the same respondent? If never → Type 1. | Zero eligible donors; block silently outputs 100% null, no error raised. |
| **2 — Partial split** | Some items in a block are answered by everyone in a routing group, others only by a subset | Within a routing group, compare per-item null rates for items proposed in one block; a large spread flags Type 2. | Donor pool restricted to "answered everything"; inflated donor concentration, reduced diversity, no warning. |
| **3 — Respondent-specific item sets** | Items gated by each respondent's own prior selections, not a shared routing rule | Null pattern varies respondent-by-respondent in a way no single upstream binary gate explains; an identity/selection variable records which object applies to which slot. | Null pattern is handled correctly, but donor and anchor may not have selected the same objects — a matching problem, not a missingness problem. |
| **4a — Unjustified bundling** | Items share identical null pattern (no gate conflict at all) but lack a substantive statistical relationship | Correlation / Cramér's V / mutual information between *answered values* (not missingness) falls below threshold, **and** Step 4b clears (see check order) | Forces one donor to match on unrelated dimensions at once; diluted fidelity, inflated concentration, no warning raised — undetectable by any gate-based check. |
| **4b — Masked structural constraint** | Items look splittable by correlation alone, but a hard combinatorial rule (rank-without-replacement, allocation-sums-to-100, forced-choice/MaxDiff) requires them to stay merged | Compare observed vs. chance-expected collision/violation rate across sub-items using each item's own marginals; a near-zero real-violation rate is a hard constraint that **overrides** the correlation reading | Splitting anyway lets synthetic data produce impossible combinations (e.g. the same option chosen twice where the source forbids repeats). |
| **5a — Cross-block derived-gate fragmentation** | Two or more items in *different* blocks jointly source one derived/computed gate governing downstream eligibility or branching | Read the derivation formula for every derived/computed variable; list every source variable and which block it lives in. Sources spanning more than one block → Type 5a. | If the sources are donated independently, the reconstructed gate can land on a category the anchor never actually qualified for, silently misrouting the synthetic respondent to the wrong downstream branch. |
| **5b — Cross-block allowed-value / subset constraint** | No computed gate variable; instead, one question's valid answers are directly restricted to a subset of another question's selections, across blocks | Read every question's stated response-universe restriction ("show only items selected in..."); trace it to the source question's block | If the two are donated independently, a synthetic respondent can answer with an item they never selected in the source question — an impossible combination. |

### Mandatory check order (apply per candidate block, after gate-safety is confirmed)

Run in this order. Steps 1a/1b/1c can each independently override Step 2,
per-item, not only per-block — they do not need to agree with each other.

| Step | Check | If triggered |
|---|---|---|
| **1a** | Structural/combinatorial constraint check (Type 4b) | Hard constraint found → keep block merged. Overrides Step 2 regardless of correlation result. |
| **1b** | Cross-block derived-gate dependency check (Type 5a), using the manifest's `derived_gates` entries | Item is a joint source with an item from a different block → that item (not necessarily the whole block) must be placed in a co-donation unit with its partner. A plain `sequence_group` only preserves relative ordering — it does not guarantee joint consistency, so it is not sufficient here. |
| **1c** | Cross-block allowed-value/subset dependency check (Type 5b) | Item's allowed values are restricted to another block's selections → register in `value_subset_constraints`; require co-donation or post-hoc validation against the source item, not `sequence_group` ordering alone. |
| **2** | Substantive correlation/independence test (Type 4a) — correlation or mutual information on *answered values*, never on missingness | Only items that cleared 1a/1b/1c are eligible here. Below threshold → split into sub-blocks (optionally `sequence_group`-linked to preserve residual weak correlation). At/above threshold → keep merged. |

A weak correlation reading alone is **necessary but not sufficient**
evidence to split — Step 1 must clear first, in order, every time.

### Two mandatory pre-classification checks

Before finalizing any variable's role, run both of these:

1. **Secondary-gating-role check.** For every variable you are about to
   classify `reconstruct` or `excluded`, explicitly check whether **it
   itself** is the computed gate variable in any derived-gate relationship
   — i.e. whether *its own* value (null/0/1) predicts downstream
   respondents' eligibility. If it does, its `gate_role` must be
   `derived_gate` — regardless of how strongly it otherwise resembles a
   plain mirror/recode of another variable. Do not skip this because a
   variable "looks like" a simple recode; check its actual downstream
   usage.
   **Do not apply this to a variable merely because it is listed as one
   of the *source* variables feeding another gate's computation.** Being
   a source input to a derived gate does not make the source itself a
   gate — only the computed/derived gate variable that downstream
   nullness is actually keyed on gets `gate_role = derived_gate`. A
   source variable that is itself a genuine respondent answer shown to
   everyone on its routing path (e.g. an outcome-mirror variable) keeps
   `gate_role = none` and must have a non-null value for every respondent
   on that path — confusing "is a source of" with "is" a derived gate
   causes real reconstruct variables to be wrongly nulled in synthetic
   output.
2. **Presence audit** (only possible when a spec is available). Before
   classifying anything, extract every hidden/computed variable name
   referenced anywhere in the spec's routing or derivation language
   ("PROGRAMMER NOTE", "Base:", "SHOW IF", or platform-equivalent phrasing)
   and confirm each one appears in the datamap. For any that is **missing
   from the datamap entirely**:
   - Do not leave it silently absent.
   - Read the same routing/derivation text that revealed its existence —
     it usually states the formula directly, in terms of source columns
     the datamap already has.
   - Compute its actual value for every respondent from those source
     columns and add it as a real, populated column in the enriched
     datamap output — not a placeholder.
   - Classify it (commonly `reconstruct` + `derived_gate` if it gates
     anything downstream) and register it in `derived_gates` with its true
     source items, so those sources are placed in the same co-donation
     unit.
   - Only if it genuinely cannot be reconstructed from any existing source
     column should it be logged as a deliberate, reviewed waiver in
     `flagged_for_review` — never simply left absent.

### No-spec statistical fallback (Type 5a / 5b only, when no spec is available)

This is a weaker, data-only safety net for the one case that otherwise has
**no** data-only detection method. It surfaces a *candidate* footprint; it
cannot recover the actual rule and cannot guarantee detection of a
low-prevalence gate. Document any hit as probabilistic harm reduction, not
as confirmation — and always mark it `flagged_for_review`.

**For Type 5a (derived-gate fallback):**
1. For every gated downstream item `D`, find the single best-fitting
   upstream predictor and its classification accuracy (does the
   predictor's value determine whether `D` is null/non-null).
2. Keep only the "residual" `D`'s — best single-item accuracy elevated
   above chance (roughly 60–70%+) but still below the ~99% bar normally
   used to accept a single-source gate.
3. For each residual `D`, and for each candidate pair of items `(X, Y)`
   sitting in two different blocks, cross-tabulate `D`'s null/non-null
   status against every joint value of `(X, Y)`; take the majority
   `D`-outcome per cell as that cell's prediction, and compute the joint
   pair's overall accuracy.
4. Flag `(X, Y, D)` as a Type 5a candidate only when **both** hold: joint
   accuracy clears the same ~99% bar used for single-source gates, **and**
   it exceeds each item's individual single-item accuracy by a meaningful
   margin (roughly 10+ points). The margin requirement is what specifically
   detects "needs two sources" rather than re-detecting one item that was
   already close to sufficient alone.
5. When it fires: do not attempt to guess the combining rule. Force the
   flagged items into a co-donation unit anyway, even though the reason for
   the link is unknown — over-cautious joint donation costs some donor-pool
   flexibility; a silently wrong downstream branch costs correctness. The
   asymmetry favors caution.

**For Type 5b (value-subset fallback):** check whether, across nearly all
respondents, every answered value in a candidate constrained question is
contained within that same respondent's own selected set on a candidate
source question in a different block. A high-confidence containment rate
(with no or negligible violations) flags a candidate `value_subset_constraints`
entry — still `flagged_for_review`, since the fallback cannot confirm intent.

## Routing manifest JSON schema

Six content sections, plus lightweight top-level metadata. Every gate,
derived gate, or constraint entry must cite its evidence (spec citation,
crosstab/accuracy result, or phi value) — never assert a gate without
stating how you know.

**Always write the manifest file, and always include all six section keys
as JSON arrays, even when a project has zero findings of every type.** A
survey with no routing gates, no derived gates, no loops, no sequence
groups, no block classifications, and no value-subset constraints is a
valid outcome, not a reason to skip producing this artifact or to omit a
key. For any section with no findings, write an explicit empty array
(`[]`) for that key — never omit the key and never write `null` for a
list-type section (reserve `null` strictly for the scalar fields already
documented as nullable, e.g. `primary_routing_split.gate_variable` and
`survey_spec`). This gives a downstream reader (e.g. an ATHENA-side
parser) an unambiguous, always-present signal: the key exists and is an
empty array means "reviewed, none found"; a missing file or a missing key
means the review never ran or did not complete.

```json
{
  "project_id": "string",
  "generated_at": "ISO-8601 timestamp",
  "source_files": {
    "survey_data": "path or filename",
    "datamap": "path or filename",
    "survey_spec": "path or filename, or null if not provided"
  },
  "primary_routing_split": {
    "gate_variable": "variable_id, or null if the survey has no single dominant branch",
    "groups": [
      {"value": "code", "label": "string", "n_respondents": 0}
    ],
    "note": "string"
  },
  "routing_gates": [
    {
      "gate_variable": "variable_id",
      "gate_values": "['code', '...'] — ALWAYS an explicit list of individual codes, e.g. [2, 3, 4, 5]. NEVER a range/hyphen string such as '2-11' to mean 'every code from 2 to 11'. ATHENA v2.2.1 auto-expands a hyphenated range string and logs a warning when it does, but do not rely on that: a manifest built on an older engine version (or any other string-set consumer) will treat '2-11' as one literal code that matches nothing, nulling every controlled variable for every respondent. Write the explicit list every time.",
      "controls": ["variable_id", "..."],
      "evidence": "spec citation and/or null-pattern confirmation"
    }
  ],
  "derived_gates": [
    {
      "gate_id": "string identifier for this gate",
      "source_variables": ["variable_id", "... (one or more, may span multiple blocks)"],
      "gated_variables": ["variable_id", "... (one or more)"],
      "gate_type": "individual_specific_selection | eligibility_flag | other",
      "reconstruction_rule": {
        "plain_english": "string",
        "python_expression": "string"
      },
      "mechanism_confidence": "gate_and_mechanism_confirmed | gate_confirmed_null_pattern_only | gate_confirmed_mechanism_unconfirmed | mechanism_inferred_no_spec",
      "mechanism_confidence_note": "string, required for ALL mechanism_confidence values -- must contain the structured five-field evidence record (Precursor scan completed / Candidates tested / Null-pattern accuracy / Value-direction accuracy / Classification / Action taken). A narrative description without these fields is treated as incomplete. See Step 4g for the required format. State exactly what about the value-derivation mechanism (e.g. a ranking/priority/tie-break rule) remains unconfirmed, even though the gate itself (presence/null pattern) is confirmed",
      "evidence": "derivation rule citation and/or crosstab accuracy"
    }
  ],
  "loop_instances": [
    {
      "stem": "string",
      "description": "string",
      "instances": [
        {"id": "variable_id or block id", "slot": 1, "n_respondents": 0}
      ],
      "identity_variable": "variable_id resolved via three-tier procedure (spec → instrument → data scan); null only if all three tiers were exhausted and documented in note",
      "requires_identity_matching": true,
      "note": "string"
    }
  ],
  "sequence_groups": [
    {
      "group": "string",
      "blocks": ["block id", "..."],
      "conflict_flag": "null | GATE_CONFLICT_TYPE_1 | TYPE_4A | TYPE_4B | TYPE_5A | TYPE_5B",
      "note": "string",
      "resolution": "string, required if conflict_flag is not null"
    }
  ],
  "block_classification": [
    {
      "block_id": "question_id or a named sub-item subset, e.g. '<question_id>_r3'",
      "variables": ["variable_id", "..."],
      "block_type": "question_block | allocation_block | sparse_share_block | rank_without_replacement_block | forced_choice_maxdiff_block | other",
      // rank_without_replacement_block: use when column values within
      // a respondent row must be distinct (e.g. ranking tasks where each
      // position can only be assigned once). ATHENA v2.0.12 validates this
      // post-synthesis and emits DEFECT_rank_or_maxdiff_violation_{block_id}
      // if the synthetic violation rate exceeds the real rate by >5pp.
      // forced_choice_maxdiff_block: use when each task has a paired
      // best/worst choice (c1/c2 columns) that must not select the same
      // item. ATHENA v2.0.12 validates this and emits the same DEFECT_.
      // Both types should also carry recommendation: co_donation_unit
      // (enforced at donation time) AND the correct block_type
      // (enforced at validation time) — defence in depth.
      "conflict_type": "null | 1 | 2 | 3 | 4a | 4b | 5a | 5b",
      // block_type is REQUIRED for all entries. For Type 4b conflicts
      // use rank_without_replacement_block or forced_choice_maxdiff_block
      // as appropriate — ATHENA v2.0.12 reads this field to determine
      // which post-synthesis violation checks to run.
      "evidence": "string",
      "recommendation": "keep_merged | no_action | split | split_with_sequence_group | co_donation_unit — NOTE: for Type 5a/5b, co_donation_unit must appear on ALL affected blocks, not just the downstream one. A block_classification entry groups variables that are donated atomically from one donor; if upstream and downstream blocks have separate entries they will be donated independently."
      // GROUPING vs INFORMATIONAL recommendations (v4.01 — engine-enforced
      // distinction, ATHENA v2.2.1+). Only keep_merged and co_donation_unit
      // are "grouping" values: every variable listed under either one is
      // forced into the same physical donation block at synthesis time,
      // keyed by block_id. Every other value (split,
      // split_with_sequence_group, no_action) is informational/metadata
      // only and has no effect on how variables are grouped for donation.
      // Use no_action for a reviewed-and-cleared finding whose correct
      // disposition is "no change" — e.g. a scope-check that confirms two
      // already-separately-scoped blocks are correctly separate and should
      // NOT be combined. Do not use keep_merged to record that: keep_merged
      // is a grouping instruction, so using it as a documentation-only
      // "nothing to do here" annotation will silently force every variable
      // named in the entry into one merged donation block — a real,
      // observed root cause of oversized co-donation blocks and
      // tight-conditioning collapse on at least one project. If the
      // finding is "reviewed, no action needed," record it with
      // no_action, never keep_merged.
      // block_id uniqueness (hard requirement, v4.01): a block_id used on
      // two or more GROUPING entries (keep_merged/co_donation_unit) must
      // list exactly the same variable set on every one of those entries.
      // ATHENA v2.2.1+ raises a hard error at manifest-load time if it
      // finds the same block_id on two grouping entries with different
      // variable sets, rather than silently picking one. If two different
      // findings legitimately apply to overlapping-but-not-identical
      // variable sets, give them distinct block_ids. (split/no_action
      // entries are not subject to this check since they do not group
      // anything — reusing a block_id across multiple informational scan
      // passes, e.g. to annotate the same candidate block from several
      // independent conflict checks, is fine.)
      //
      // ILLUSTRATIVE EXAMPLE ONLY — hypothetical, not a template to copy.
      // Block granularity (how many variables belong in one co_donation_unit)
      // is an empirical, per-survey question — it depends on how many
      // variables must be internally consistent and how large a real donor
      // pool exists that can satisfy all of them simultaneously at once. It
      // must be re-derived from each project's own data and its own
      // battery architecture; never assumed from a prior project's result
      // or treated as a fixed rule to replicate. For example: suppose a
      // value_subset constraint links two PARALLEL-INDEXED batteries
      // one-for-one per index (e.g. a per-item "considered" flag whose
      // value is constrained to a subset of a per-item "rated" value,
      // repeated across many indices). Consolidating every index into one
      // large co_donation_unit block can produce a very high
      // no-exact-match fallback rate, because a single donor must match on
      // every index at once — and a fallback donor can distort the real
      // null/value pattern for the whole block. Splitting into one small
      // co_donation_unit per index can sharply reduce fallback by letting
      // the donor search condition on far fewer variables per draw.
      // Whether this trade-off is right for a given survey, and what
      // block size actually works, must be confirmed by checking observed
      // fallback rates on that project's own data — a different survey's
      // battery architecture (number of variable blocks per item, whether
      // indices are truly independent, etc.) may call for a different
      // answer entirely, including one large block being correct. Cross-
      // index coherence, if still wanted, is preserved via a
      // sequence_group for that battery family, not by block size. The
      // post-donation null guard (ATHENA v2.1.2+) enforces any
      // value_subset_constraints entry after donation as a safety net
      // regardless of block size.
    }
  ],
  "value_subset_constraints": [
    {
      "constrained_question": "variable_id or block id",
      "source_question": "variable_id or block id",
      "relationship": "allowed_values_subset_of_selected",
      "allowed_values": "optional explicit list of codes the constrained question may legally take, e.g. [3, 4]; omit the key entirely to let the engine infer the allowed set from observed donor data instead. ALWAYS write explicit codes when this key is present — NEVER range/hyphen notation (e.g. '3-5' instead of [3, 4, 5]), for the same reason as gate_values above. ATHENA v2.2.1 auto-expands a range string here too and logs a warning when it does, but do not rely on the auto-correction — write explicit lists.",
      "evidence": "string",
      "confidence": "confirmed_by_spec | data_only_fallback"
    }
  ]
}
```

**v4.01 — two value_subset_constraints authoring patterns, named so they
are recognizable across projects (ATHENA v2.2.1+):**

- **Multi-source union.** When one constrained_question's allowed values
  must be the union of several different, independent source_questions
  (e.g. a question asks about "vendors you know," and a respondent could
  have named any given vendor through any of several earlier, unrelated
  roster questions — brand awareness, prior usage, an open-ended mention —
  with no single question covering all of them), write **one
  value_subset_constraints entry per source_question**, each with the same
  `constrained_question`. Do not try to combine multiple sources into a
  single entry, and do not assume the sources need to be co-located in the
  same `block_classification` block for this to be enforced — ATHENA
  v2.2.1+ groups all entries sharing a `constrained_question` at load time
  and enforces the union of their allowed-value sets automatically.
  **Known engine limitation to flag when reading post-synthesis QA
  output:** as of v2.2.1, the post-donation enforcement correctly uses the
  union, but the separate `validate()` defect-rate check still evaluates
  each source_question's entry independently, not as a union. This means a
  multi-source constraint that is genuinely satisfied (the donated value
  is valid under the union of all sources) can still show a non-zero
  `DEFECT_value_subset_violation` count in the QA report, purely because
  it fails one individual source's narrower check in isolation. Do not
  treat a non-zero count alone as proof of a real defect for a
  multi-source constrained_question — first check whether more than one
  value_subset_constraints entry shares that constrained_question before
  concluding the data is actually wrong.
- **Scalar pull-from-multiselect.** When a single scalar (non-indexed)
  question's answer must be one of the options the respondent actually
  selected in an earlier multi-select battery (e.g. "which of the items
  you selected above is your top priority?"), register it as an ordinary
  value_subset_constraints entry with `constrained_question` as the
  scalar question and `source_question` as the multi-select battery's
  stem. Detection signal: spec language describing the question as
  pulling, piping, or auto-punching an answer from a previously-selected
  set (e.g. "[PN: PULL SELECTED FROM <source>]", "autopunch if only one
  selected"), or a scalar question whose answer codes are a strict subset
  of another battery's option codes with near-100% containment in the
  data. No special `block_classification` action is required for this
  pattern — ATHENA v2.2.1+'s post-donation null guard detects the scalar
  shape automatically and nulls any donated value that was not actually
  among the respondent's own selections. Cite the pattern name ("scalar
  pull-from-multiselect") in the entry's `evidence` field so a later
  reviewer understands why this is a single-column constraint rather than
  a per-index one.

**v4.01 — segment pins and routing/derived gates (no manifest change
needed, ATHENA v2.2.1+).** If a `routing_gates.gate_variable` or a
`derived_gates` source variable is also used as a segment pin (a variable
whose value is fixed/forced for an entire synthesis segment, e.g. a
boosting cell), do **not** remove its routing_gates/derived_gates entry
just because the variable's value is constant for that segment — the
entry is still required so the off-path null guard knows which
controlled/reconstruct variables to null for segments where the variable
is *not* pinned, and ATHENA v2.2.1+ correctly reads the pinned value
directly (rather than a misaligned pool-level fallback read) for both
outcome/control variables and reconstruct variables when resolving the
gate for the pinned segment itself. Engine versions before this fix could
silently use the wrong row-order fallback value for a pinned gate
variable; that is an engine concern, not a reason to change manifest
authoring.

**Build this manifest with `T.build_manifest(...)`, never a hand-rolled
dict.** It calls `validate_derived_gates_schema()` and
`validate_loop_instances_format()` automatically and raises before writing
if any `derived_gates` entry uses different key names (e.g.
`variable`/`controls` instead of `source_variables`/`gated_variables`) or
any `loop_instances` entry omits `requires_identity_matching`, or sets it
(or populates `identity_variable`) without a non-empty `instances` list
with `id`/`slot` on every item. This matters because
ATHENA_package_v2_0_10's `athena_core.py` reads those keys literally — an
entry under any other name, or an incomplete `loop_instances` entry, is
not an error it surfaces; it is silently treated as empty/inactive, so
ATHENA's value-based off-path null guard and donor gate-consistency
constraint (Change 7), or the Change 8C cross-slot identity/duplicate
check, never fire at all. (Observed in practice: a project's
`loop_instances` entry named an `identity_variable` and described identity
matching in its `note`, but never set `requires_identity_matching: true`
nor populated `instances` — Change 8C's cross-slot check read
`if not loop.get('requires_identity_matching'): continue` and silently
skipped the whole loop, while the project's own QA report showed
`cross_slot_dup_violations: 0`, indistinguishable from a passing check.
`validate_loop_instances_format()` now catches this at manifest-build time
instead of as a false-clean QA report.)

---
# Workflow — Session B

**Read the handoff file before doing anything else.** Session B starts
from the state Session A left behind — the gold datamap (typed, roles
assigned, gate_roles confirmed, reconstruction rules authored), the
EvidenceLedger (all gate_role, reconstruction, identity, and precursor
evidence records logged), and the open-items list. Without loading these,
Session B has no validated starting state and must not proceed.

**The handoff file is NOT a checkpoint.** Checkpoints
(`_checkpoint_<project>/`) are intra-session scratch state used when
Session A is *interrupted mid-run*. The handoff is a deliberate export
written at the *end* of Session A, after checkpoints were cleaned up.
Do not look for or load checkpoints in Session B — they will not exist.

```python
from ddt_review_toolkit import load_handoff
from tango.prep.io_utils import read_datamap_csv

# The analyst provides this path — it was printed at the end of Session A.
handoff = load_handoff(
    handoff_path="work/_handoff_<project>.json",
    read_datamap_csv_fn=read_datamap_csv,
)

project         = handoff["project_id"]
dm              = handoff["dm"]           # gold datamap DataFrame
ledger          = handoff["ledger"]       # EvidenceLedger restored from disk
open_items      = handoff["open_items"]   # list of unresolved items from Session A
step_log_path   = handoff["step_log_path"]

# Also restore any extra paths Session A included:
survey_data_path = handoff.get("survey_data_path")
spec_path        = handoff.get("spec_path")

# Reload the survey data (not in the handoff — too large to serialise)
import pandas as pd
df = pd.read_csv(survey_data_path) if survey_data_path else None
```

**Before proceeding to Step 5:**
- [ ] `load_handoff()` completed without raising
- [ ] `dm` has the expected row/variable counts (print `len(dm)` and
  `dm["variable_id"].nunique()` and confirm they match Session A's report)
- [ ] `open_items` reviewed — address any items Session A flagged before
  running Steps 5-14
- [ ] `ledger` has entries — call `ledger.summary()` and confirm the
  mandatory gate_role / reconstruction / identity evidence records are present

---

## 5. Parallel loop detection

Identify batteries structurally identical but applied to different objects
(vendors, brands, products, etc.). Signals: identical question wording
applied to multiple objects referenced by a slot/pipe; a shared column
stem with a slot suffix (whatever this project's actual naming convention
is — do not assume a specific pattern); progressive null counts across
instances; an identity/selection variable recording which object occupies
each slot. For each loop found, record the stem, every instance and its
respondent count, the identity variable (if one exists), and whether
identity matching is required for coherent donation (Type 3).

**Rule out fixed, non-randomized batteries before calling something a
loop.** A shared slot-suffix naming pattern (e.g. `r1`…`rN`) across
several sibling questions looks structurally identical to a real loop, but
is not one if the *content* at each slot position is fixed and identical
for every respondent (e.g. a standard multi-item battery where slot 3 is
always the same fixed topic/item for every respondent, not a randomized/
rotated object). The distinguishing test: compare `variable_label` (or
the per-item label text, not just `question_title`) across the same slot
position for every sibling question in the suspected set. If the label
text at each position is identical across respondents and across sibling
questions (no "[VENDOR NAME]"-style substitution, no per-respondent
variation), it is an ordinary fixed battery with per-item skip logic at
most (handle any gating under Step 4f) — not a Step 5 loop, and it needs
no identity variable. Only proceed with the three-tier identity-variable
resolution below when the slot content is actually randomized/rotated per
respondent (confirmed by varying label text or a spec-documented
randomization scheme). (Observed in practice, generalized: a project had
several sibling batteries sharing the same slot-suffix naming convention
and the same fixed topics in the same order for every respondent —
correctly identified as a non-loop battery only after comparing
`variable_label` text across all the sibling questions at each slot
position; the project's one genuine loop elsewhere had a documented
per-respondent randomized item assignment and a real identity variable,
confirming the two cases look superficially similar but are not.)

**Content-is-identity loops — a distinct subtype the three-tier procedure
below does not cover.** The three-tier identity-variable resolution
procedure assumes the identity of the object in a slot is recorded by a
*separate* variable distinct from the slot's content (the vendor-loop
model: one column says *which* vendor is in slot N, another column holds
*that vendor's rating*). Some loops have no such separate variable because
the slot's own value *is* the object identity — there is nothing else to
resolve. The canonical case is a MaxDiff/forced-choice item-display
battery: `hItem1_N`..`hItem4_N` each hold the feature code randomly
assigned to that display position for task N, and a separate pick variable
(e.g. `Q50_Nc1`, `Q50_Nc2`) records *which position* the respondent chose.
There is no missing identity column to find via Tier 1/2/3 — the content
variables already are the identity — so do not run the three-tier
procedure on this subtype; it will either find nothing (correctly, since
there is nothing to find) or mislead you into treating an unrelated
precursor as an "identity variable."

What content-is-identity loops *do* need, which vendor-style loops do not,
is **donation-time coupling between the content slots and any variable
that indexes into them.** If a `reconstruction_rule` elsewhere in the
datamap performs a dynamic/indexed lookup into this loop's content
columns — recognizable by an f-string or indexed `row.get()` pattern such
as `row.get(f"hItem{int(row.get('Q50_1c1'))}_1")` — then the looked-up
content family (`hItem*_1`) and the indexing variable it reads
(`Q50_1c1`) must be donated from the *same* donor, or the reconstructed
value represents a random, meaningless pairing instead of the real
respondent's preference. This is a block-donation problem, not an
identity-variable problem: flag it for Step 6's `block_classification`
with `recommendation: co_donation_unit` (see Step 6 below), not for
`identity_variable` in `loop_instances` — and (v3.22) cite this loop's
`loop_id`/`stem` in that `block_classification` entry's `evidence` field,
the same requirement that applies to the parallel-attribute-family
subtype below, so the Step 6 completeness self-check can confirm either
subtype was actually dispositioned rather than only eyeballed. Use
`detect_indexed_reconstruction_dependencies()` in `ddt_review_toolkit.py`
to find these dynamic-lookup rules mechanically across the whole datamap
instead of inspecting every `reconstruct` rule by hand — it returns, for
every match, the index variable and the indexed column family that need
to be co-donation-grouped together. (Confirmed against
`ATHENA_package_v2_0_10`'s actual donation loop: `_run_sequential` draws
exactly one donor index per block and copies every column in that block
from it, so grouping the content family with its indexing variable in one
`block_classification` entry is sufficient and the only engine-recognized
way to guarantee this coupling — `ddt_role` stays `profiling` for the
content slots the whole time; this is a grouping decision, not a role
change.)

**Content-is-identity loops with parallel attribute families (conjoint/
DCM/MaxDiff designs) — a second co-donation trigger, independent of the
indexed-lookup case above (v3.22).** Some content-is-identity loops have
*no* indexing variable at all and therefore no
`detect_indexed_reconstruction_dependencies()` hit, yet still need
co-donation. This happens when a single stimulus (a DCM "concept"/"card",
a MaxDiff item set, etc.) is described not by one content-family stem but
by *several sibling stems*, each randomized independently per slot, that
only become one coherent object when read together — e.g. a conjoint task
where `hBrand_N`, `hPAID_N`, `hROLE_N`, `hINVESTMENT_N`, and `hSERVICED_N`
(N = task number) are five separate attribute families, each its own
content-is-identity loop with `requires_identity_matching: false`, but all
five describe the *same* concept card for the same task/slot. Donating
each family from its own independent `question_group` block (ATHENA's
default when no override is given) lets the five attributes on one
synthetic card come from five different real respondents' random
assignments, which can produce attribute combinations the survey's own
design forbids. **The telltale sign this matters, not just a theoretical
risk:** search the spec text captured during Step 4f/4g evidence-gathering
for conditional-display or illustrative-card language connecting two or
more of the sibling families (e.g. "IF BRAND = INDEPENDENT FINANCIAL
ADVISOR THEN ROLE OF FINANCIAL ADVISOR CANNOT BE NO FINANCIAL ADVISOR") —
if found, independent per-family donation can synthesize a card the real
instrument could never have shown. Record this subtype in `loop_instances`
with `loop_type: "content_is_identity"` (in addition to
`requires_identity_matching: false`) so it is distinguishable from an
ordinary fixed battery, and name every sibling attribute-family stem in
the entry's `note`. This is a Step 6 `block_classification` /
`co_donation_unit` disposition, same mechanism as the indexed-lookup case
— see item 0 below, which now covers both triggers.

**Finding this trigger mechanically, naming-convention-agnostic (v3.22).**
Spotting sibling attribute-family stems by eye only works when you
already know (or guess) the project's naming convention — a prior design
of this detector was rejected specifically because it assumed a
`stem_N`-style digit-suffix convention that is not universal. Call
`T.detect_parallel_attribute_family_candidates(dm)` instead: it clusters
`question_group`s purely by their *content* (the exact ordered tuple of
`variable_label` text across each group's members), with zero assumption
about variable-name shape, so it works the same whether a project calls
its instances `DCM1_tasks`/`DCM2_tasks`/… or anything else. A cluster
whose instances also repeat in a consistent relative row order within the
datamap (a **local**, self-verifying check — it does not assume row order
reflects administration order anywhere else in the datamap, since that
global assumption is false in practice, e.g. a derived geography variable
can sit dozens of rows away from the raw question it was built from) is
returned at `confidence: "content_and_row_order"` together with any
response/pick variable confirmed by matching its answer-code cardinality
against the cluster's own slot count — this is the only automatic
evidence this function will ever produce for `response_variables`, it
never guesses a singleton as a pick variable from cardinality alone,
decoupled from row-order confirmation, because that was tried during
design and reintroduced false positives. A cluster that recurs by content
but never forms a confirmed row-order cycle is still returned, just at
the lower `confidence: "content_signature_only"` with an empty
`response_variable_candidates` and a note to resolve the response
variable (if any) by hand — this covers real but coincidental
label-signature reuse that is not a loop at all (e.g. the same
brand/vendor name list reused verbatim across two unrelated
grids), which must not be auto-treated as a confirmed loop. Running this
detector is fully automatic and requires no project-specific input; what
still requires analyst judgment is deciding, for each `content_signature_only`
hit, whether it is a genuine loop needing a `loop_instances`
entry or a coincidental reuse that should instead get a `"Step 5"`
disposition note in `reasoning` explaining why it was reviewed and
rejected (see the Step 5 completeness check in the checklist below, which
requires one or the other for every hit this detector ever surfaces).

**Robustness under interruption/distractor templates (v3.22,
pressure-tested).** If the respondent-facing loop is interrupted
mid-sequence by an unrelated question, or an unrelated distractor battery
coincidentally shares a Tier-1 label-signature with part of the real
loop, the detector is guaranteed to never silently drop a confirmed
instance from its output. Worst case it fragments one true loop into
multiple `content_and_row_order`/`content_signature_only` entries (e.g.
what should be "8 instances, 1 entry" can come back as "2 entries, 3 +
5 instances") — but every instance's variables still appear in some
entry. Treat unexpected fragmentation itself as a signal: if a loop you
know should be contiguous returns as several separate entries, check the
datamap for an inserted question or a coincidentally-identical label
elsewhere before assuming the real loop is smaller than it is.

**The loop's own response variable is part of the same unit, not a
separate variable (v3.22 — generalizes beyond the DCM example above).**
Many parallel-attribute-family loops also have a task-level
pick/response variable whose value is generated by the respondent
comparing or selecting among that specific randomized content — a
forced-choice pick (e.g. `DCM1_N`), a MaxDiff best/worst pair, a rating,
an allocation, etc. That variable's value only means something in
relation to the exact content it was a response to, so it must be
donated from the same donor as the content families — independent
donation would let a synthetic "chose slot 2" answer get paired with
slot-2 content drawn from an unrelated donor's random assignment,
decoupling the response from the stimulus entirely. This is a distinct
and more fundamental risk than the attribute-combination-integrity risk
above, and needs capturing even when the two risks happen to share one
fix. Whenever such a variable exists for the loop, record its stem(s) in
a new `response_variables` field on the `loop_instances` entry (a list,
to also cover designs with more than one response variable per instance,
e.g. MaxDiff best *and* worst) — e.g. `"response_variables": ["DCM1_N"]`
— in addition to naming it in `note` for human readability. Set
`response_variables: []` (or omit it) only when the loop genuinely has no
such variable (a pure profiling/exposure loop with nothing chosen from
it). Like `loop_type`, this field is a documentation convention read by
the Step 6 completeness check below, not one enforced by
`validate_loop_instances_format()` — omitting it on an older project
simply means this narrower check has nothing to verify, the same
accepted scope limit `loop_type` already has.

**Self-check before proceeding — mechanized (v3.21), not self-graded.**
Before moving on from Step 4h or Step 5, call
`T.find_incomplete_mechanism_evidence_hits(manifest['derived_gates'])`
(also re-run automatically inside `run_completion_audit()` — see Step
9/13) rather than counting and eyeballing entries by hand. It returns
every `derived_gate` entry with `mechanism_confidence:
gate_confirmed_mechanism_unconfirmed` whose `mechanism_confidence_note`
is missing one or more of the six required evidence-record markers. If
it returns anything non-empty, stop and complete the record now. Do not
proceed to Step 4h or Step 5 until it returns an empty list. This is a
hard gate — not a suggestion — and is now enforced mechanically rather
than resting on an analyst's own recount of their own work.

**Identity variable resolution — three-tier procedure (mandatory for
every loop instance).** The identity variable for a loop slot is the
variable that records which object (vendor, brand, product) occupies that
slot for a given respondent. It is analytically essential: without it,
an analyst reading the synthetic data cannot interpret which object a
rating or score refers to. It is also required by ATHENA's Change 7
identity re-draw mechanism — if it is null in the manifest, identity
matching cannot fire and vendor ratings may be donated from donors
evaluating a different vendor than the anchor. Resolve it in this order:

**Tier 1 — Survey specification.** The spec should always be available.
Check it first. Look for: dynamic text insertion placeholders ("[VENDOR
NAME]", "[PRODUCT]", "[INSERTED ITEM]") in the question text for loop
battery items; programmer notes referencing a piped or looped variable
by name; `SOURCE_VAR` or similar labels on loop questions. If the spec
names the identity variable directly, use that name. Verify it exists
in the data with the expected value set (a small integer set matching
the row indices or codes of the loop objects). If the spec names it but
the variable is absent from the data, flag it as a known gap and set
`identity_variable: null` with a note explaining the spec reference and
the absence.

**Tier 2 — Survey instrument (if available as a separate file).** If
a survey instrument file (distinct from the spec — e.g. the live
questionnaire export, a preview link, or a fielded version of the
question text) is available, check the rendered question text for each
loop battery item. Dynamic insertion will appear as "[PIPE: variable_name]"
or a filled-in value if a preview record is available. Cross-reference
any named variable against the data. Note: the spec should always be
present; the instrument is an additional source when available and
should be checked if Tier 1 left the identity variable unresolved.

**Tier 3 — Data-only scan (when Tier 1 and Tier 2 leave it
unresolved).** Apply the precursor-variable search procedure from the
mechanism confidence section, with the identity variable itself as the
target G:

1. Find variables X whose null pattern co-occurs with the loop battery's
   null pattern at ≥95%.
2. Among those, find variables X whose value set is a subset of the loop
   object codes (vendor row numbers, brand codes, etc.) — i.e. X takes
   integer values that map onto the loop's slot indices or object
   identifiers.
3. Test whether X's value for slot N predicts which object appears in
   slot N's battery responses (e.g. does X==3 predict that the slot N
   battery responses match the responses for object 3 elsewhere in the
   data?).
4. If a match is found at ≥95% accuracy, use X as the identity variable.
   Set `mechanism_confidence` to `gate_and_mechanism_confirmed` if
   accuracy is ≥99%, or `gate_confirmed_mechanism_unconfirmed` with a
   partial-rule note if between 95–99%.

**Use the toolkit for steps 1-2 of the Tier 3 scan.**
`tango.prep.identity_scan.scan_identity_candidates()` (re-exported as
`run_identity_tier3_scan()` in `ddt_review_toolkit.py`) mechanizes the
null-pattern co-occurrence search and the value-set subset check
directly against the data and returns ranked candidates with their
accuracy figures. It does **not** automate step 3 (the cross-slot
confirmation that X's value for slot N predicts the actual object
content of slot N) — that still requires a manual crosstab against the
loop battery responses, though `T.build_cross_slot_comparison_table()`
(v3.18) mechanizes the agreement-rate arithmetic once you tell it which
battery column and which "elsewhere in the data" reference column should
agree per slot key, returning a per-slot match-rate table so the manual
review is reading agreement rates rather than recomputing crosstabs by
hand; it still does not decide which columns those are or resolve the
candidate for you. Tier 1 and Tier 2 also remain manual (they read
the spec/instrument, not the data). Use
`render_identity_evidence()` to assemble the full structured note below
from the Tier 1/2 manual inputs plus the Tier 3 scan result, instead of
hand-formatting it, and log it to the project's `EvidenceLedger`.

**If all three tiers fail:** Set `identity_variable: null` and
`requires_identity_matching: true`. Document in the loop instance `note`
field: (a) what was searched in the spec, (b) whether an instrument was
available and checked, (c) what variables were tested in the data scan
and why none qualified. Do not leave `identity_variable: null` without
this documentation — a silent null is indistinguishable from a variable
that was never looked for.

**Mandatory evidence record for identity variable resolution.** Every
loop instance must have a `note` field containing a structured resolution
record in this format, regardless of outcome:

```
Tier 1 (spec): [variable named / not named. If named: column found /
not found in data].
Tier 2 (instrument): [checked / not available. If checked: result].
Tier 3 (data scan): [run / skipped because Tier 1/2 resolved it.
If run: candidates tested, null-pattern accuracy, value-set match].
Resolution: identity_variable = [column name / null].
Reason for null (if applicable): [one sentence].
```

A `note` field containing only narrative text without these structured
fields is incomplete. A loop instance with `identity_variable: null`
and no evidence record will be treated as a step that was never
attempted — not a genuine failure to find the variable.

**Consequences of a null identity_variable in ATHENA v2.0.5+.** When
`identity_variable` is null, three engine mechanisms are silently
disabled for that loop:
- **Change 8A** (block-level identity pinning) does not fire — identity
  variables are populated by reconstruction rules instead, which may be
  unconfirmed or partially recoverable.
- **Change 8B** (identity eligibility constraint) does not fire — donors
  are not constrained by slot identity during selection, so a donor whose
  slot 1 vendor differs from the anchor's can be selected.
- **Change 8C** (cross-slot consistency check) has nothing to check and
  reports zero violations regardless of actual consistency.

A null `identity_variable` therefore silently degrades synthesis quality
for the entire loop in ways that neither TANGO's distributional tests nor
ATHENA's own validation can detect. The three-tier resolution procedure
above is mandatory, not best-effort. A documented exhaustive failure
(all three tiers genuinely tried and failed) is acceptable; an undocumented
null is not.

**Analyst-essential flag.** Regardless of whether the identity variable
can be populated, flag in the datamap every variable that serves as a
focal referent for a loop battery — i.e. every variable whose value
determines the object a respondent is rating or evaluating in a loop slot.
These variables must be present and populated in the synthetic output for
the data to be interpretable. If Tier 3 fails to recover a formula, do not
accept a permanent null as a known gap — reclassify the variable's
`ddt_role` to `outcome` (see "Role model" above and Step 4h) so it is
populated by direct donation instead. Leaving it `reconstruct` with no
recoverable formula guarantees exactly the missing-value outcome this flag
exists to prevent.

**Awareness constraint for slot identity and vendor flag rules.** When
writing reconstruction rules for variables that assign an object (vendor,
brand, product) to a respondent's slot — including slot identity variables,
vendor eligibility flags, and vendor selection flags — the rule must
respect the respondent's awareness of that object. A vendor can only
occupy a slot or receive a flag value of 1 if the respondent is aware of
them. Awareness is typically recorded as a separate binary variable
(e.g. `aware_vendorsrN == 1`). Include this as a guard condition in the
Python expression:

```
float('nan') if row.get('Q14') != 2 else (1 if (row.get('aware_vendorsrN') == 1 and <other conditions>) else 0)
```

Omitting the awareness guard can produce identity assignments where a
vendor occupies a slot for a respondent who is unaware of them — which
ATHENA's Change 8C cross-slot consistency check will flag as awareness
violations. Each violation represents a synthetic record whose identity
variable and awareness flag are inconsistent, making the record
analytically uninterpretable for vendor-level analysis.

(Observed in practice: a vendor-loop identity variable held the vendor
code occupying a given slot. The spec referenced it as the piped name in
the relevant question text and it was correctly identified as the identity
variable from Tier 1. However, its reconstruction rule was left as "exact
algorithm not fully recoverable" because the slot-assignment ordering was
not documented in the spec. Running the Tier 3 data scan would have found
a partial precursor with sufficient accuracy to populate `identity_variable`
and enable ATHENA's identity re-draw mechanism. Because `identity_variable`
was null in the manifest, the re-draw did not fire, and donated scores came
from respondents evaluating different objects than the anchor — a silent
content misattribution undetectable by null-pattern or distributional tests.
A second, independent fix compounds with Tier 3 resolution: because this
variable's rule was unrecoverable, it should also have been reclassified
`ddt_role = outcome` rather than left `reconstruct` — keeping it
`reconstruct` excluded it from the donation pool entirely, so even
ATHENA's Change 8A block-level identity pinning had nothing to read and
the variable remained null in synthetic output regardless of the manifest
fix. Running Tier 3 helps Change 7's identity re-draw; reclassifying to
`outcome` is what makes Change 8A work. Apply both where applicable — they
are complementary engine mechanisms, not alternatives.)

## 6. Block structure and gate-conflict detection

For each question-level block (or each battery identified by shared
structure), run the full taxonomy:

0. **Content-is-identity loops from Step 5 land here first — two
   independent triggers, both require a disposition (v3.22: trigger b
   added; trigger a is the original v3.20 rule).**
   a. If Step 5 flagged a dynamic/indexed `reconstruction_rule` dependency
   (via `detect_indexed_reconstruction_dependencies()` or manual
   inspection), add one `block_classification` entry per indexed instance
   with `recommendation: co_donation_unit` and `variables` listing every
   content-family column for that instance *plus* the indexing variable(s)
   that read it (e.g. for a MaxDiff task N: `hItem1_N`, `hItem2_N`,
   `hItem3_N`, `hItem4_N`, `Q50_Nc1`, `Q50_Nc2`). **(v3.22)** If this loop
   also has a `loop_instances` entry with `loop_type:
   "content_is_identity"`, also cite that loop's `loop_id`/`stem` in this
   entry's `evidence` field — required for the same reason as trigger (b)
   below: the completeness self-check cannot otherwise tell this loop
   apart from one that was never dispositioned at all, since both
   subtypes legitimately share `loop_type: "content_is_identity"` and
   neither populates `loop_instances.instances` (there is no separate
   identity record for either subtype).
   b. **(v3.22)** If Step 5 recorded a `loop_instances` entry with
   `loop_type: "content_is_identity"` and `requires_identity_matching:
   false` describing *multiple parallel attribute-family stems that
   jointly compose one stimulus/slot* (see Step 5's "parallel attribute
   families" subtype — e.g. a DCM/conjoint task whose `hBrand_N`,
   `hPAID_N`, `hROLE_N`, `hINVESTMENT_N`, `hSERVICED_N` families each
   describe one attribute of the same concept card), add one
   `block_classification` entry grouping every sibling family's columns
   for that loop **plus every stem listed in that `loop_instances`
   entry's `response_variables` field, if set (per Step 5)** with
   `recommendation: co_donation_unit`, and **cite the loop's `loop_id`
   (or `stem`) — and, if `response_variables` is non-empty, each of those
   stems too — in the `evidence` field** (e.g. `"Step 6: co_donation_unit
   for content-is-identity parallel-attribute loop DCM1_tasks (response
   variable DCM1_N) — see loop_instances"`) so the completeness check
   below can confirm both citations mechanically. This applies even when
   no indexed-lookup `reconstruction_rule` exists anywhere in the
   datamap. **Two risks, not one, can apply here and both are corrected
   by the same `block_classification` entry:** attribute-combination
   integrity (the synthesized card must respect any spec-documented
   cross-family constraint) always applies; response/stimulus pairing
   (the loop's own pick/rating/allocation variable must be donated from
   the same donor as the content it responded to, exactly like trigger
   (a)'s indexing variable) applies whenever `response_variables` is
   non-empty. An earlier draft of this item claimed only the first risk
   applied here ("not index/content pairing") — that was incorrect and is
   corrected now. If trigger (a) already applies to the same loop and
   already lists the same variable as its indexing variable, one combined
   `block_classification` entry satisfies both triggers; a second,
   duplicate entry is not required.
   For both triggers: do this even though the content columns are
   `ddt_role = profiling` and any indexing/pick variable may be
   `ddt_role = outcome` — `block_classification` groups by donation
   atomicity, not by role, and `_build_blocks()` reads it at higher
   priority than the self-referential `question_group` these variables
   would otherwise default to (one singleton block per variable, which is
   the actual bug this step prevents). Confirmed against
   `ATHENA_package_v2_0_10`: every variable listed in one
   `block_classification` entry's `variables` is donated from the same
   single donor in one pass (`_run_sequential`), so this is the only
   engine-recognized way to keep the content and its index (trigger a) or
   the sibling attribute families and their response variable(s)
   (trigger b) together.
   Do **not** attempt this via `question_group` — Step 7a forbids merging
   distinct `question_id`s there, and it is lower priority than
   `block_classification` in `_build_blocks()` regardless.

   **Self-check before proceeding — mechanized (v3.22), not self-graded.**
   Call `T.find_undispositioned_loop_co_donation_hits(
   manifest['loop_instances'], manifest['block_classification'])` (also
   re-run automatically inside `run_completion_audit()` — see Step 9/13).
   It returns every `loop_instances` entry with `loop_type:
   "content_is_identity"` and `requires_identity_matching: false` whose
   `loop_id`/`stem` is not cited in any `co_donation_unit` block's
   `evidence` field — **and**, whenever that entry also sets
   `response_variables`, any listed stem not also cited there. Each
   returned hit's `missing` field names exactly what is absent
   (`"loop_id"` and/or `"response_variable:<stem>"`). If it returns
   anything non-empty, stop and add (or correct) the `block_classification`
   entry now — this is a hard gate, same treatment as the Type 5a/5b
   self-check further down this step.

   **A second, earlier self-check for trigger (b) specifically (v3.22,
   not self-graded).** The check above only verifies a `loop_instances`
   entry that already exists gets a proper disposition — it cannot catch
   a trigger-(b) battery that was never entered into `loop_instances` in
   the first place (this is exactly how a real project's repeating
   per-brand task battery was originally missed). Before relying on the
   check above, call `T.find_undispositioned_parallel_family_candidates(
   dm, manifest['loop_instances'])` (also re-run automatically inside
   `run_completion_audit()`) to re-derive the full candidate list from
   the datamap's content fresh, independent of whatever is already in the
   manifest. Every cluster it returns needs one of two outcomes before
   Step 13: either a `loop_instances` entry per the item-0b procedure
   above, or — for a cluster that turns out to be coincidental
   label-signature reuse, not a genuine repeating loop — a `"Step 5"`
   disposition note in the cluster's own `reasoning` column explaining why
   it was reviewed and rejected. If it returns anything non-empty with
   neither outcome recorded, stop and resolve it now.

   **Worked example — a detector returning a different result than
   expected (correct vs. incorrect response).** On a real project,
   a live call to this same detector at this point in a run returned **0**
   clusters, while the identical call made later against a reloaded state
   of the same datamap returned **3**.
   - *Incorrect response (what actually happened on that run, later
     reverted after user correction):* treat the 0-cluster result as a
     non-finding, then separately disposition a large block of variables by
     matching their names against a hardcoded list of known stem prefixes
     so the Step 13 completeness
     check downstream would pass regardless of what the detector actually
     returned. This produced a passing audit with no traceable connection
     to the detector's real output — exactly the failure the
     traceability rule above exists to prevent, and it was only caught
     because the user asked why the disposition count didn't match the
     logged call.
   - *Correct response:* treat the 0-vs-3 discrepancy itself as the
     finding, log the raw `0` return value per the step log requirement
     above with an explicit "unexpected — does not match later reload"
     note, and stop before dispositioning anything from it. Investigate
     by comparing the datamap's actual state (row order, and the
     `question_group`/`variable_label` values the detector depends on)
     at the live call point against the reloaded state, rather than
     assuming the later, larger result is simply "the real answer" to
     carry backward. If the cause cannot be found before the step must be
     closed out, report the literal discrepancy to the user — including
     both return values and that the cause is unconfirmed — instead of
     silently substituting either number's disposition for the other's.

0b. **Geography co-donation grouping from Step 4b lands here too (v3.20).**
   Take the full list of geographic-unit-taxonomy matches recorded in Step
   4b **that passed the respondent's-own-location scope check** (see Step
   4b's "Critical scope limit" — exclude any taxonomy match describing a
   different entity's geography, e.g. markets/regions a company serves)
   and add one `block_classification` entry grouping all of them —
   `recommendation: co_donation_unit`, `conflict_type: null` (this is a
   consistency grouping, not a detected conflict), `block_type: other`.
   `evidence` should name the detection method ("geographic-unit taxonomy
   match on title/label, scoped to respondent's-own-location") and list
   every matched variable, plus any taxonomy-keyword match that was
   excluded by the scope check and why. This is required even when none
   of the matched variables shows explicit derivation text, and even when
   some are directly-asked survey questions rather than hidden/computed
   fields — the taxonomy match alone is sufficient grounds, per Step 4b.
   As with item 0 above, do this via `block_classification`, not
   `question_group` (same priority-ordering and Step 7a reasons apply).
   If a later check in this step (Type 1-5) finds
   that one of the geography variables must be split out (e.g. a genuine
   gate conflict), that split takes precedence for that specific
   variable — document the exception in this entry's `evidence` rather
   than silently dropping the variable from the group.

   **Informational note — pinned/boosted group members (no analyst action
   required).** If a project uses a boosting cell / pin on one of the
   grouped geography variables (e.g. `Urbanicity_US` pinned to force an
   oversample of urban respondents), `ATHENA_package_v2_1_0`+ automatically
   constrains donor eligibility for the rest of that block to donors whose
   own raw value matches the pin, so the group stays internally consistent
   with the pinned value with no extra manifest entry, datamap column, or
   reviewer checklist step needed. On engine versions before v2.1.0, this
   was not enforced — a pinned group member was silently dropped from its
   block and the remaining members could be donated inconsistently with
   the pin. This is an engine-side fix, not a Pass 3 review requirement;
   it is noted here only so a reviewer reading this step understands why
   no additional check is needed on current engine versions.

   **Related but distinct (v4.01) — a pinned variable that is also a
   routing/derived gate.** The note above is about a pinned variable's
   donor-eligibility constraint *within its own co_donation_unit block*.
   Separately, if a pinned variable is also named as a
   `routing_gates.gate_variable` or a `derived_gates` source variable
   (i.e. it gates other variables' nullness, not just its own donation
   consistency), see the Routing manifest JSON schema's segment-pins note
   above — do not remove that routing_gates/derived_gates entry just
   because the variable happens to be pinned for this segment.
1. Confirm gate safety first — check for Type 1 (never-both-non-null
   pairs), Type 2 (uneven null rates within a routing group), and Type 3
   (respondent-specific item sets needing identity matching). Any Type 1
   found means: **split immediately** — do not proceed to Type 4/5 analysis
   on a block that isn't gate-safe yet.
2. Once gate-safe, run the mandatory check order (1a → 1b → 1c → 2) from
   the Reference section to catch Type 4a/4b/5a/5b. Record every
   conflict-type finding, its evidence, and its recommendation in
   `block_classification`.

   **Mandatory evidence record for every block_classification entry.**
   Every entry in `block_classification` must include a structured
   `evidence` field in this format — not a narrative description:

   ```
   Conflict type: [null | 1 | 2 | 3 | 4a | 4b | 5a | 5b].
   Detection method: [how the conflict was identified].
   Affected blocks: [list ALL blocks involved in this conflict].
   Recommendation: [keep_merged | split | split_with_sequence_group | co_donation_unit].
   Applied to all affected blocks: [YES — list them | NO — reason].
   ```

   The fifth field is the critical one. For Type 5a and 5b conflicts,
   `co_donation_unit` must be set on EVERY block involved in the
   relationship, not just the downstream one. A common failure mode is
   correctly identifying the conflict and setting the recommendation on
   the gated/downstream block but leaving the source/upstream block with
   `keep_merged`. This produces the correct classification but no actual
   co-donation enforcement — ATHENA's `_build_blocks()` only treats
   variable sets as indivisible when ALL of them appear together in a
   single `block_classification` entry with `recommendation:
   co_donation_unit`. If the upstream and downstream blocks have separate
   entries, they will be donated independently regardless of the
   downstream block's recommendation.

   **Self-check before proceeding to Step 7 — mechanized (v3.21), not
   self-graded.** Call
   `T.find_inconsistent_co_donation_blocks(manifest['block_classification'])`
   (also re-run automatically inside `run_completion_audit()` — see Step
   9/13) rather than eyeballing the list by hand. It parses every
   `conflict_type: 5a`/`5b` entry's "Affected blocks" list and returns any
   relationship where not every affected block has its own
   `recommendation: co_donation_unit`. If it returns anything non-empty,
   stop and add the missing recommendation now. This is a hard gate — do
   not proceed to Step 7 until it returns an empty list.

3. Where Step 2 recommends a split but a residual weak correlation
   remains, use `sequence_groups` to preserve adjacency rather than forcing
   full co-donation or discarding the relationship.
4. **Vectorized pre-screen (run this first — do not defer it).**
   `tango.corr.value_gates.detect_block_conflicts_batch` runs a batch
   pre-screen across all block pairs at once, flagging Type 1, Type 2, and
   Type 4a candidates (mutually-exclusive paths, null-rate spread, and
   weak-correlation bundling, respectively). Run it at the *start* of this
   step on large datamaps (per the Step 0 planning note) — roughly a 3x
   speedup over testing every block pair by hand. It intentionally does
   **not** cover Type 3, 4b, 5a, or 5b — those require respondent-identity
   variables, domain combinatorial rules, or spec derivation language that
   cannot be inferred from data alone, so they still require the manual
   check order above. Treat its output as a triage list of which block
   pairs to examine first, not a final classification.

   Immediately after running it, filter out pairs where **both** blocks are
   already fully documented (every member `variable_id` has
   `gate_role=routing_gate`, a non-null `reconstruction_rule`, or
   `ddt_role=excluded`) — the same known-gate-aware technique
   `triage_candidate_gates` uses for single predictors, applied here at the
   block-pair level. On a ~200-block datamap this cuts the manual-review
   list by roughly 80%. (Observed in practice on a real project: several
   thousand raw
   flagged pairs reduced by roughly 80% after this filter; the remaining Type 1
   pairs converged on two genuinely new, previously-undocumented gates —
   one question gated by another question's answer set, the exact
   complement of an already-registered gate, and a set of sub-items
   sharing the same predictor as an already-registered gate.)

   `min_group_size` (default 10) requires respondents on **both** sides of
   a Type 1/Type 2 comparison before flagging it — without this, a block
   that is entirely unanswered across the whole dataset (a dead/placeholder
   column) would trivially satisfy "mutually exclusive" against every other
   block and flood the output with meaningless hits. This was an actual bug
   found and fixed this session: on a real project it cut raw Type 1 hits
   by roughly 80%.

   **Scope boundary for Type 4a:** only treat a Type 4a hit as actionable
   when the two blocks are plausible candidates for being the *same*
   composite block that should be split (e.g. two sub-items inside one grid
   that look unrelated) — not as a blanket finding for every cross-question
   pair in the datamap. Two near-universally-administered (e.g. 100%
   response rate), topically-unrelated questions will always show "high
   co-answer, weak correlation" and is expected, not a defect. (Observed in
   practice: running the batch pre-screen across all question-level
   blocks on a real project produced hundreds of Type 4a hits spanning
   mostly-unrelated question_ids such as a substantive question vs. a
   record-ID or platform paradata field —
   all were universally-answered, unrelated base-population items with no
   merge case; none required individual remediation.)

   **Allocation (sum-to-100) blocks have a narrower engine-side safety net
   than other Type 4b structural-constraint blocks — weight manual review
   accordingly.** Type 4b covers three structural-constraint patterns:
   rank-without-replacement, allocation-sums-to-100, and forced-choice/
   MaxDiff. ATHENA v1.3.2+ runs its own automatic test for the allocation
   case specifically — it demotes a sum-to-100 block from strict
   joint-eligibility donation to ordinary per-item donation when the
   block's mean pairwise phi falls below a threshold (sparse-share
   detection). **As of v2.0.12, rank-without-replacement and
   forced-choice/MaxDiff blocks also have engine-side validation:**
   ATHENA's `validate()` now checks the post-synthesis violation rate
   for these block types and emits a `DEFECT_rank_or_maxdiff_violation_`
   entry if the synthetic violation rate exceeds the real rate by more
   than 5 percentage points. This is a post-synthesis check (Part A),
   not a donation-time guard — the co_donation_unit recommendation
   remains the primary enforcement mechanism. Both are required:
   co_donation_unit prevents violations at donation time; the correct
   block_type enables the post-synthesis check as a defence-in-depth
   safety net if the manifest review missed or mis-scoped a block.
   An allocation block's Type 4b review therefore carries somewhat
   lower relative risk than the other two patterns, but all three
   should be checked.

   Use the same candidate-only framing for the Step 6 cases this batch
   pre-screen does **not** cover: `detect_respondent_specific_item_candidates()`
   narrows likely Type 3 blocks, `flag_type5a_block_fragmentation()` surfaces
   derived gates whose listed source variables span multiple blocks, and
   `detect_value_subset_candidates()` implements the no-spec Type 5b
   containment fallback. As with `detect_block_conflicts_batch`, each one
   exists to shrink the manual review queue, not to replace the taxonomy,
   check-order, or confirmation standard above.

## 7. Sequence groups

Identify blocks that should be donated adjacently because their
cross-question relationship matters analytically: same-object batteries
from Step 5, conceptually linked measures (e.g. an importance rating and a
usage measure for the same construct), and any Step 6 split that left a
residual correlation worth preserving. Record the blocks each group
contains and why adjacency matters.

**`sequence_groups` controls donation ordering only — it does not enforce
joint consistency.** Ordering adjacent blocks increases the probability
that the same donor is selected for related blocks, but ATHENA's engine
does not guarantee it. For Type 5a/5b links where a donor's values across
multiple blocks must be internally consistent (e.g. source columns and
their gated downstream batteries), joint consistency is enforced
exclusively via `recommendation: co_donation_unit` in
`block_classification` — not via any field in `sequence_groups`.

When a Step 6 Type 5a/5b finding requires joint consistency: set
`recommendation: co_donation_unit` on every affected block in
`block_classification`. You may also add a `sequence_groups` entry to
document the relationship and preserve adjacency ordering, but the
sequence group entry alone — including any `co_donation_required` field
within it — does not enforce co-donation in the engine. Only
`block_classification` does.

**This is a validated failure mode, not a theoretical concern.**
Sequential hot-deck donation (ATHENA's default since v1.3.2) has
documented evidence of real correlation collapse when a sequence/ordering
relationship is missed: one measured pair fell from `r_seed=0.695` in the
real data to `r_synth=0.039` in synthetic output when donated without a
sequence-group constraint — a near-total loss of a real, moderately
strong relationship. Treat an un-flagged sequence group with the same
seriousness as an un-flagged gate conflict, not as a lower-priority
nice-to-have.

## 7a. Question group baseline default (donation blocks)

`question_group` identifies sets of variables that must be generated and
validated together as a single unit rather than independently (see the
"Datamap schema" and "Glossary" sections above for its broadened v2.0
semantics covering block-conflict sub-items).

**Baseline default only:** for every variable, if `question_group` is
blank, set it to that variable's own `question_id`. This guarantees the
column is never blank and gives every variable a self-group.

Do **not** merge different `question_id`s into a shared `question_group`
during this review, even if they look structurally related (e.g. a raw
battery and a recode of it) — that judgment call is left to the human
analyst in Pass 3. The only exception is the sub-item split/link case
Step 6 explicitly determines (a single row/column of a grid needing its
own `question_group` distinct from its siblings) — that is a block-conflict
finding, not a merge of unrelated questions, and must be documented with
`reasoning` like any other Step 6 finding.

## 8. Populate `flagged_for_review`

Mark `flagged_for_review = TRUE` on every row where you are genuinely
uncertain — a borderline type call, a role judgment call, a gate found only
via the no-spec statistical fallback, a presence-audit variable that could
not be fully reconstructed, or any Type 4/5 finding based on a small
sample or a diffuse (rather than concentrated) signal. Write a specific,
answerable question into `flagged_review_note` for each — never a vague
"double check this."

## 9. Validate and save the enriched (gold) datamap

**Before performing the real (non-dry-run) in-place overwrite below for
the first time this run, copy the current in-place
`datamap_ddt_typed_<project>.csv` to a sibling backup (e.g.
`<same name>.pre_review_backup.csv`).** The in-place overwrite is
one-way: once it executes, the file at that path is the enriched gold
datamap, not the fresh Pass-1 state, and this script cannot simply be
re-run against it a second time (Step 3/4a logic assumes a fresh Pass-1
starting state and will misclassify or crash against already-enriched
input). A cheap backup copy avoids needing to regenerate Pass-1 from the
silver datamap if a second run is ever needed.

**If you ever do need to re-run this review and the in-place file has
already been overwritten by a prior Step 9 (no backup exists)**, do not
re-run this script directly against it. Regenerate a fresh Pass-1 file
first via `tango.prep.gold_pipeline_v2.run_pass1(datamap, work_dir,
project)` against the project's silver datamap — note `run_pass1` skips
saving (silently, not an error) if a file already exists at the target
path, so the already-enriched file must be moved aside first.

**If you are dry-testing this script's own logic before a real run**,
redirect every output path together — in-place datamap path, timestamped
gold datamap path, manifest path, report path, and log path — to
throwaway names. Redirecting only one (e.g. just the in-place path) still
writes real, non-decoy artifacts at the other paths into the live work
directory as a side effect.

```python
from tango.prep.io_utils import read_datamap_csv, coerce_int_columns
from tango.prep.roles_v2 import (
    validate_roles,
    validate_gate_roles,
    validate_scale_exclude_consistency,
)

dm = read_datamap_csv(typed_path)
# ... populate ddt_type, ddt_role, gate_role, scale_exclude, dk_code,
#     question_group, reconstruction_rule, reasoning, flagged_for_review,
#     flagged_review_note ...
validate_roles(dm)
validate_gate_roles(dm)  # enforces derived_gate -> ddt_role == 'reconstruct'
validate_scale_exclude_consistency(dm)  # enforces dk_code repeated on EVERY row
                                         # of a variable with any scale_exclude=TRUE
                                         # row, not just the escape row itself
coerce_int_columns(dm).to_csv(gold_datamap_path, index=False)
```
Name the output `gold_datamap_<project>_<YYYYMMDD_HHMMSS>.csv`.

**Always write this timestamped gold artifact. Additionally overwrite the
datamap you loaded in Step 1, in place, with the same enriched content.**
This skill's project convention (see "Inputs" above) treats the loaded
datamap path as the project's live working file — downstream notebook
steps and the user read from that path directly, not from a timestamped
filename they'd have to discover. Writing only the timestamped artifact
without the in-place update leaves the live working file stale and out of
sync with the review that was just performed. Do not treat "which one did
the user mean" as ambiguous: do both, every run.

> ⚠️ **Known failure mode — verify before finishing.** A prior run wrote
> only the timestamped `gold_datamap_*.csv` and skipped the in-place
> overwrite of `datamap_ddt_typed_<project>.csv`. The notebook's
> `reload_after_review()` only ever reads the in-place file, so it silently
> loaded the stale, un-reviewed Pass-1 datamap (no `profiling`/`reconstruct`
> roles, no `gate_role` column) on every subsequent run — a real data-loss
> bug that was hard to diagnose because both files existed and looked
> plausible on their own. **Before reporting this step complete, explicitly
> re-read both files back from disk and confirm `ddt_role` and `gate_role`
> value counts are identical between the timestamped gold datamap and the
> in-place `datamap_ddt_typed_<project>.csv`.** If they differ, the in-place
> write did not happen (or happened before other edits) — fix it before
> moving on.

**Do not perform the parity re-check above (or the Step 0/4f vectorized
gate scans, or the Step 3c datetime heuristic, or the Step 3
type-reclassification completeness scan) by manually re-deriving them from
memory. Call `T.run_completion_audit(dm, df, gold_path, in_place_path,
read_datamap_csv, manifest=manifest, ledger=ledger,
ledger_required_keys={...}, ledger_save_path=ledger_path,
helpers_used=[...], spec_text=spec_text)` and treat a raised `ValueError`
as this step failing, not as something to catch and ignore.** This exists
because a real run reached a finished, human-readable Step 13 report
while two checklist items were silently still open — a Step 3c
`text`→`datetime` reclassification that `set_type()` silently no-op'd
because it guards on `question_type=='text'`, which is exactly what Step
3c targets (fixed by passing `allow_text_source=True`, as shown in 3c
above — but older calls written without that flag, or any future
Step-3-style reclassification that forgets it, will still silently
no-op), and the Step 9 parity re-check above, simply skipped under the
belief the save step alone was sufficient. A second real run
left an entire `categorical` battery never
evaluated by Step 3 at all — see the Step 3 multi-escape-code note above —
with no
audit trail distinguishing "reviewed and kept categorical" from "never
looked at." All three were only caught by a manually-triggered
second-pass audit after the report was already written.
`run_completion_audit()` mechanizes that second pass so it runs every
time instead of depending on an analyst remembering to re-derive it. It
hard-fails (raises) on:
  - a Step 9 gold/in-place parity mismatch,
  - any `confidence == 'high'` datetime candidate not already typed `datetime`,
  - any Step 3 type-reclassification candidate whose question has neither
    been reclassified nor received recorded `reasoning` (v3.18),
  - a missing manifest key (when `manifest` is supplied),
  - a mandated `EvidenceLedger` key with no logged record, when `ledger`
    and `ledger_required_keys` (a `{category: [expected_keys...]}` mapping
    — e.g. `{"gate_role": find_variables_needing_gate_role_check(dm,
    manifest), "identity_variable": [...every loop needing
    resolution...]}` — use the mechanical generator for `gate_role` rather
    than hand-typing the list, see Step 4g) are supplied (v3.18) — since
    only `run_gate_role_check()`/`run_reconstruction_check()`/
    `run_identity_tier3_scan()`/`run_precursor_scan()` write to the
    ledger, this also catches a hand-typed note with no corresponding
    mechanized call,
  - any `flagged_for_review=TRUE` variable id missing from `report_text`
    entirely, when `report_text` is supplied (v3.18, use at the Step 13
    call site once the draft report text exists),
  - **(v3.20)** any Step 4a plumbing-sweep hit, Step 4b profiling-sweep
    hit, or Step 4d escape-code hit with no logged disposition — these
    three checks (`scan_plumbing_candidates`/`scan_profiling_candidates`/
    `scan_escape_codes` paired with their matching
    `find_undispositioned_*_hits()` function) are now re-run fresh inside
    the audit itself, not just left as a standalone call earlier in the
    workflow, closing the same "the toolkit function exists but nothing
    forces it to actually be checked at the end" gap that motivated this
    whole function originally,
  - **(v3.20)** when `spec_text` is supplied: any spec-declared
    hidden/derived variable present in the datamap but uncited in
    `reasoning` (Step 4a Tier-2 citation), or declared but with no
    plausible datamap match at all (Step 4e presence audit) — both via
    `extract_spec_hidden_declarations(spec_text)` paired with
    `find_undocumented_spec_hidden_vars()` /
    `find_missing_spec_declared_variables()`. Skipped, not failed, when
    `spec_text` is not supplied,
  - **(v3.21)** when `manifest` is supplied: any `derived_gates` entry
    with `mechanism_confidence: gate_confirmed_mechanism_unconfirmed`
    whose `mechanism_confidence_note` is missing one or more of the six
    required evidence-record markers (`find_incomplete_mechanism_evidence_hits()`),
    mechanizing the Step 4g "Self-check before proceeding,"
  - **(v3.21)** when `manifest` is supplied: any `block_classification`
    entry with `conflict_type: 5a`/`5b` whose "Affected blocks" are not
    ALL marked `recommendation: co_donation_unit`
    (`find_inconsistent_co_donation_blocks()`), mechanizing the Step 6
    "Self-check before proceeding to Step 7,"
  - **(v3.21)** any row with a blank `question_group`
    (`find_blank_question_group_rows()`), mechanizing Step 7a's baseline
    default rule,
  - **(v3.21)** any `flagged_for_review=TRUE` row with a blank
    `flagged_review_note` (`find_unflagged_missing_notes()`), mechanizing
    the Step 8 note requirement,
  - **(v3.21)** when `report_text` is supplied: any of Step 11's ten
    required summary section headings missing from the drafted report
    (`find_missing_step11_sections()`), or any of Step 12's five required
    12a-12e subsection headings missing (`find_missing_step12_subsections()`)
    — both mechanize checklist lines that previously had no backing
    function; a section/subsection being genuinely empty is not an excuse
    to omit its heading, and these checks fail on the heading's absence,
    not on its content.

It also surfaces, without auto-resolving: the Step 0/4f missingness-gate,
value-gate-triage, and indexed-reconstruction-dependency counts (so they
can be checked against what Step 10's manifest actually registers), and —
when `helpers_used` is supplied — a `maturity_summary()` of which mandatory
helpers this run relied on are still `provisional`/`new`/`unknown` per
`T.HELPER_MATURITY`, replacing the single whole-module, date-stamped
caution earlier versions of this skill carried. When `ledger_save_path`
is supplied it writes the full `EvidenceLedger` to disk every call
(including failed ones) so the evidence trail survives the run instead of
living only in memory. Run `run_completion_audit()` once more, unchanged,
immediately before Step 13 — not only here — since edits made between
Step 9 and Step 13 (e.g. late manifest fixes) can reintroduce exactly the
gaps it catches; pass `report_text` on that final call once the report
draft exists.

## 10. Produce the routing manifest JSON

Assemble the six sections plus metadata exactly as specified in the schema
above. Every entry must include real variable/block IDs from this
project's own datamap — never a placeholder or an example name. Cite
evidence for every gate, loop, and constraint. Write with
`tango.prep.io_utils.write_json_file()`, named
`gold_routing_manifest_<project>_<YYYYMMDD_HHMMSS>.json`.

**Write this file every run, with all six section keys present, even if
every section is `[]`.** A project with zero gates of a given type is a
legitimate finding, not a reason to omit that key or skip the file —
downstream consumers (e.g. an ATHENA-side parser) need a file that always
exists and always has all six keys, so "key present and empty" reliably
means "reviewed, none found" rather than being confused with "manifest
missing or incomplete."

**Populate `mechanism_confidence` on every `derived_gates` entry — never
leave it blank.** Use `gate_and_mechanism_confirmed` when both the gate
(presence/null pattern) and the specific value-derivation mechanism are
verified per Step 4h; use `gate_confirmed_mechanism_unconfirmed` for the
common "downstream gate is exact but the upstream value/ranking/tie-break
rule isn't fully recoverable from the spec" pattern (e.g. a slot variable
that reliably gates its target question, but whose priority-order
derivation can't be confirmed); use `mechanism_inferred_no_spec` when no
spec was available and the mechanism is inferred from data/labels alone.
This is a structured counterpart to `flagged_for_review`/
`flagged_review_note` in the datamap, not a replacement for them — a
`derived_gates` entry with `mechanism_confidence !=
gate_and_mechanism_confirmed` should also have its source datamap
row(s) flagged, so the same uncertainty is visible whether a reader is
looking at the datamap or only the manifest.

**`gate_confirmed_mechanism_unconfirmed` requires an upstream search to
have actually been run, not just spec silence.** Do not assign this tier
on the reasoning "the spec doesn't name the mechanism" alone — that only
justifies it once the Step 4f recursive-tracing search (candidate
co-missing/value-gate scan, or an explicit check against earlier
selection/awareness batteries for loop-slot variables) has been run
against the gate variable itself as dependent and failed to surface a
confident predictor. State in `mechanism_confidence_note` what was
searched and why it came up empty (or below the sample-size/base-rate
guards), the same way a "no predictor found" residual is documented
elsewhere in Step 4f. If that search was never run, the entry is
incomplete, not merely low-confidence — go run it before writing the
manifest, since an unsearched gap here is exactly what leaves the true
upstream link out of `routing_gates` entirely and causes synthesis to
reproduce a flat, unconditional approximation of what is really a
sparser, conditional null rate (see the Step 4f recursive gate-chain
tracing note on confirmed derived_gates still needing their own upstream
predictor).

**Precursor-variable search procedure (mandatory for every
`gate_confirmed_mechanism_unconfirmed` gate).** Before assigning this
confidence tier, run the following data-driven check against the *full
pre-exclusion dataset* (not the trimmed ATHENA input). The goal is to
find a variable already in the data that can serve as a proxy for the
unconfirmed mechanism — either fully or partially.

For each gate variable `G` with an unconfirmed mechanism:

1. **Null-pattern scan.** Find every variable `X` in the full dataset
   such that `X is null` perfectly (≥95%) predicts `G is null` and
   `X is non-null` perfectly (≥95%) predicts `G is non-null`. These are
   candidate precursors — they share G's routing path. Restrict
   candidates to variables whose name stem or question number suggests
   a logical relationship to G (same question family, same loop slot,
   immediately preceding question in the instrument).

2. **Value-direction test.** For each candidate X from step 1, check
   within the non-null rows:
   - Does `X == 0` perfectly (100%) predict `G == 0`? (No false
     positives: if X=0 implies G=0, X is a necessary condition.)
   - Does `X == 1` predict `G == 1` at ≥50% rate? (X=1 is necessary
     but not always sufficient — a cap or selection rule may prevent
     some X=1 from becoming G=1.)

3. **Classify the result and act:**

   - **Full precursor** (`X==0 → G==0` perfect, `X==1 → G==1` ≥95%):
     Mechanism is fully confirmable. Upgrade to
     `gate_and_mechanism_confirmed`. Write reconstruction rule as:
     `null if X is null else X`. Sources: X.

   - **Partial precursor** (`X==0 → G==0` perfect, `X==1 → G==1`
     between 50–95%): Null pattern and zero-values are recoverable;
     only the cap/selection logic among eligible slots is not.

     Use `mechanism_confidence: gate_confirmed_null_pattern_only`.
     This tier means: the null pattern is confirmed (ATHENA's routing
     null guard will fire correctly), but the reconstructed values are
     a known approximation. Write reconstruction rule as:
     `null if X is null else X`. Sources: X. Document in
     `mechanism_confidence_note` that the rule correctly reproduces
     the null pattern and 0-values but will assign 1 to some records
     that should be 0 (those where X=1 but the cap prevented G=1).

     Do NOT use `gate_and_mechanism_confirmed` when the cap logic is
     unconfirmed. "Mechanism confirmed" means no known residual
     inaccuracy in the reconstructed value — which is not true here.
     Using `gate_confirmed_null_pattern_only` is both more accurate
     and more useful: it tells ATHENA the null guard is safe to apply
     while honestly documenting the value approximation.

   - **Weak partial precursor** (`X==0 → G==0` perfect, `X==1 → G==1`
     below 50%): The null pattern is recoverable but the values are
     mostly wrong. Use `gate_confirmed_null_pattern_only` with the
     same rule (`null if X is null else X`) but document the weak
     value accuracy explicitly. ATHENA's routing null guard still
     benefits from the null pattern fix even when the values are
     approximate.

   - **No precursor found**: Leave as
     `gate_confirmed_mechanism_unconfirmed`. Document in
     `mechanism_confidence_note` that the precursor scan was run, what
     variables were checked, and why none qualified.

**Mandatory evidence record — non-negotiable.** The precursor scan is
only considered complete when the `mechanism_confidence_note` field
contains a structured evidence record in the following format. An entry
without this record is incomplete and must be redone before the manifest
is finalised.

```
Precursor scan completed. Candidates tested: [list variable names].
Null-pattern accuracy: [X%] for each candidate.
Value-direction accuracy (X==0→G==0): [X%]; (X==1→G==1): [X%].
Classification: [full precursor / partial precursor / no precursor found].
Action taken: [rule written as <expr> / left unrecoverable because <reason>].
```

Every field is required. Leaving any field blank or writing "see above"
is not acceptable. If you find yourself unable to complete a field, that
means the scan was not run — go back and run it.

**Use the toolkit to run the scan and render this record.**
`run_precursor_scan()` in `ddt_review_toolkit.py` accepts an optional
`ledger=` argument — pass a project `EvidenceLedger` instance and it
will log the candidates tested, accuracy figures, and classification
directly from the real scan output, then render the exact structured
format above via `EvidenceLedger`'s rendering helpers instead of you
retyping the figures by hand. This is the same statistical test as the
Step 4g gate-role null-pattern/value-input test — reuse one scan's
output for both evidence records when the same variable pair is involved
rather than re-deriving it twice.

This evidence record serves two purposes: it proves the scan was run,
and it allows a reviewer to verify the classification without rerunning
the analysis. A `mechanism_confidence_note` that contains only a
narrative description without the structured fields above will be treated
as missing.

(The most common failure mode is classifying a gate as unrecoverable
without running the precursor scan, or running it but writing a function
call instead of the inline partial-precursor rule. The evidence record
catches both: a function call cannot be documented as "rule written as
`float('nan') if pd.isna(row.get('X')) else row.get('X')`", and a
skipped scan cannot produce accuracy figures.)

4. **Use the full pre-exclusion dataset for this scan, not the trimmed
   ATHENA input.** Variables that were excluded from the ATHENA file
   as administrative or redundant may still be present in the gold
   dataset and may qualify as precursors. If a precursor is found in
   the full dataset but was excluded from the ATHENA input, flag it
   for reinclusion as `gate_only` role so ATHENA can use it for
   eligibility checking.

(Observed in practice: a set of loop-slot gate variables were marked
`gate_confirmed_mechanism_unconfirmed` because the selection algorithm —
which of multiple eligible slots actually fires per respondent — was not
in the spec. Running the precursor scan against the full dataset found a
family of pre-final loop-flag variables as partial precursors already
present in the ATHENA input file. The null pattern and zero-values matched
100%; some precursor=1 cases did not become gate=1 due to an unrecovered
cap. Upgrading to `gate_and_mechanism_confirmed` with the partial rule
resolved the under-nulling of the downstream battery — variables that had
been near-0% null in synthetic output despite being 80–100% null in real
data.)

> **Downstream dependency — reconcile after human review.** This manifest
> is produced from the datamap state *at this point in the skill run*. If a
> human reviewer later edits the gold datamap by hand (Pass 3 / nb1 Sections
> 5a-5b exclusions) — e.g. excluding a variable that was fully missing or
> manually dropped — that edit can silently invalidate this manifest: an
> excluded variable may still be referenced as a gate, gate control,
> derived-gate source/target, or block member. This skill does not re-run
> itself to catch that; instead, `tango.prep.reconcile.reconcile_manifest()`
> (wired into `01_dev_gold_v_4.01.ipynb` Section 5c, documented by the
> separate `/ddt-review-reconcile` skill) must be run after any post-manifest
> datamap edit, before the manifest is handed to ATHENA. Do not rely on this
> manifest being correct once editing has occurred downstream of this step.

## 11. Summarize

Show these sections, each as counts with a from → to breakdown and the
list of variables involved (never just a bare number):

**Type changes:** count, grouped by old → new type, list of variables.

**Role changes:** count, grouped by old → new `ddt_role`, list of
variables. Include `gate_role` assignments separately (`none` →
`routing_gate`/`derived_gate`), since it is an independent column.

**Scale exclusions:** count of codes marked `scale_exclude = TRUE`,
grouped by variable. List each variable and its excluded code(s) with
labels, and note the corresponding `dk_code` value(s) copied over for
that variable. If this section is empty, explicitly state whether that is
because no escape codes exist in this project's rating/ordinal variables,
or because Step 3's mandatory check found zero rating/ordinal variables
to begin with (the latter requires re-verifying Step 3, not just
reporting zero and moving on).

**Question groups:** count of variables defaulted to a self-group
(`question_group = question_id`), per Step 7a.

**Routing/gate findings:** how many routing gates you identified, split
by explicit / derived / implicit (co-missing group).

**Parallel loops:** how many you found, and their stems/instance counts.

**Block conflicts:** how many you detected, by type (1/2/3/4a/4b/5a/5b).

**Flagged rows:** how many rows are `flagged_for_review = TRUE`.

**Final distribution:** role counts (profiling / outcome / excluded /
identifier / reconstruct / total) and type counts as a table (columns:
Profiling, Outcome, Excluded, Total — same four-column format as v1).

**Spec availability:** whether a survey spec was available, and which
checks (if any) were skipped or downgraded to the statistical fallback as
a result.

## 12. Human review guidance

Print, in the chat response, a short guide to the flagged items, grouped
into these named categories (same structure as v1's Pass 3 guide, extended
for v2.0's gate/loop/block findings). Skip a category only if it is
genuinely empty — state that explicitly rather than omitting the heading.

**12a. Type borderline calls.** List variables where the type decision was
close. For each: state the variable, the type you chose, the plausible
alternative, and what would tip it the other way.

**12b. Role judgment calls.**
- *Profiling set review:* list all `profiling` variables; flag any that
  could reasonably be `outcome`.
- *Potential missing profiling:* flag `outcome` variables with quota or
  stratification signals kept as outcome. Explain why.
- *Near-zero-variance profiling:* flag profiling variables that may have
  near-zero variance due to screener termination.

**12c. Excluded variables — double-check.** List newly excluded variables
with non-obvious analytical value. Explain why excluded and when the
analyst might want them back.

**12d. Data quality flags.** NaN labels, code-vs-label ordering conflicts,
spec ↔ datamap discrepancies, suspicious answer code counts.

**12e. Gate, loop, and block-conflict findings.** Grouped by conflict
type, each with what you found, your best guess, and the specific
question needed to confirm. List every `derived_gates` manifest entry
with `mechanism_confidence != gate_and_mechanism_confirmed` as its own
named line item (not buried inside the general flagged-rows list) — this
is the "downstream gate exact, upstream mechanism uncertain" category,
and the user should be able to see the whole list in one place without
cross-referencing the datamap.

Budget the user's review at roughly the same ~15 minutes this kind of
pre-synthesis check normally takes; this is a confirmation pass on your
`flagged_for_review` rows, not a re-review of everything.

## 13. Write report

Write Steps 11 and 12 to:
```
<project_dir>/ddt_review_<project_name>_<YYYYMMDD_HHMMSS>.md
```
Contents: YAML header (project, date, input paths, gold datamap path,
routing manifest path), then every section from Step 11 and every
subsection from Step 12, using Markdown tables and bullet lists. The file
must be self-contained — a reader should not need to open the gold
datamap or manifest to understand what changed and why. This file is a
required deliverable of every run, not optional documentation; a run is
not complete until it has been written.

## 14. Post-write self-review (mandatory — re-open the saved files, not the draft)

After Step 13 writes `ddt_review_<project>_<timestamp>.md` to disk, the
run is not yet finished. This closes a gap `run_completion_audit()` cannot
close on its own: that function checks the *draft* text you are about to
save against a fixed list of nine known failure patterns before the file
exists — it cannot catch a claim that is wrong, unsupported, or
incomplete in a way it was not specifically written to check for, and it
never looks at the file again once it has been written.

Do this as a genuinely separate pass, not a continuation of the writing
you just did:

1. Re-open (read fresh from disk) the saved
   `ddt_review_<project>_<timestamp>.md` report and the project's
   `EvidenceLedger` (the saved CSV at `ledger_save_path`, or its in-memory
   contents if no path was used) exactly as a new reader encountering them
   for the first time — not from memory of having just written them.
2. Cross-check every claim in the report's findings sections (gates,
   loops, type reclassifications, flagged rows, block conflicts) against
   the actual gold datamap and manifest on disk — not your recollection of
   having done this already. **"At least one" is not a sufficient bar —
   this is a completeness check, not a spot-check.** For each section:
   (a) if the section reports 10 or fewer findings, verify every one of
   them individually against the datamap/manifest; if it reports more
   than 10, verify a minimum of 10 findings or 20% of them (whichever is
   greater), chosen to span the full list (not just the first N), and
   (b) separately check whether any datamap/manifest entry with evidence
   of a finding (a non-null `gate_role`, a `flagged_for_review=TRUE` row,
   a `block_classification` entry, etc.) is *absent* from the report's
   corresponding section — this direction requires scanning the full
   datamap/manifest, not sampling it. Name the specific findings/entries
   you checked (variable IDs, gate IDs, block IDs) so step 4's record is
   independently auditable — "a finding was checked" with nothing
   identifying it is not acceptable.
3. If you find a discrepancy — an unsupported claim, a finding present in
   the datamap/manifest but missing from the report, a count that doesn't
   match, or sections that contradict each other — **fix it.** Update the
   report, manifest, or datamap as needed and re-save. This is a
   correction requirement, not a note to leave for a human to resolve
   later.
4. Add a "Self-review" subsection to the report (or its YAML header)
   stating that this pass was performed, what was checked, and whether
   anything was corrected. For each findings section, name the specific
   findings/entries that were checked per step 2 (not merely "a sample was
   checked" or "findings were verified") — a reader must be able to tell,
   without re-running the review, exactly which variable/gate/block IDs
   were cross-checked and which direction (report→data, data→report) each
   one covers. State "none found" explicitly if nothing was wrong — do
   not omit the subsection merely because there was nothing to fix, and
   do not let "none found" substitute for naming what was actually
   checked.

**This is categorically different from `run_completion_audit()`.** That
function is a fixed, mechanical gate run against the in-memory draft,
checking a growing but still-fixed list of known failure shapes before
the file is written. This step is a fresh, holistic read of the file
that actually exists on disk afterward, looking for anything wrong — not
just the specific things already mechanized. Do not skip this step
because `run_completion_audit()` already passed; a clean mechanical-audit
result only means none of its specific checks failed, not that the
report is accurate or complete.

---

# Completion checklist — confirm before declaring a run done

Do not report a run as finished until you can check every line below.
Where a step is marked "N/A," state explicitly why (e.g. "no survey spec
was available") — never leave a line unaddressed.

**Every line below demands evidence of execution, not planning
language.** "I used `detect_value_based_gates`," "escape codes were
checked," or "the presence audit was done" are statements of intent, not
proof, and are not sufficient on their own for any line — cite the actual
output that resulted (a row count, a specific variable name, a printed
value, a passed assertion). Having written or referenced a helper
function earlier in a session is not evidence it was run for *this* step.
If you cannot cite the concrete output a line produced, it has not been
done yet — go back and run it before checking the box.

- [ ] **No unresolved workarounds (standing, applies to every step).**
      During this run, did any check, detector, or audit fail and get
      made to pass by hardcoding a name/value/stem list, suppressing or
      catching the error, pre-populating the expected result, or any
      other patch that is not a fix to the actual cause? If the honest
      answer is yes for even one such patch, this box **cannot** be
      checked and the run is **not** complete — explicitly list every
      such workaround still present (file, location, what it masks), go
      back and replace each one with a real root-cause fix or an honest
      reported failure, and only check this box once none remain. A run
      may not be reported as finished with an unresolved workaround still
      in the code, even if every other checklist line passes.
- [ ] **Independent anti-workaround scan (not self-graded).** The item
      above asks the same agent that wrote the code to self-report; that
      is necessary but not sufficient, since the agent most likely to
      write a workaround under time pressure is also the one grading
      itself here. Before declaring the run done, have a fresh, separate
      pass — a different subagent/context if one is available for this,
      otherwise a deliberate re-read of the diff with no memory of having
      written it — scan every project-script change made this run
      specifically for literal variable-name/value/stem lists sitting
      next to a disposition, assertion, or audit-pass path, cross-checked
      against the step log's recorded helper-call return values (a
      disposition wider than its logged return value is the signature to
      look for). Record what this pass checked and found (including
      "none found") — citing that the item above was already checked does
      not substitute for actually running this independent pass.
- [ ] **Step log completeness (ties Step 0's step-log requirement to
      this checklist).** Open `work/_step_log_<project>.jsonl` and
      confirm it has at least one line for every required `detect_*`/
      `find_*`/`scan_*`/`run_*` call named in the steps below (cross-check
      against this checklist's own step-by-step lines, not just a
      recollection of what ran) — a step whose required helper call has
      no corresponding log line has not been shown to have run it, per
      Step 0, and this box cannot be checked until a line exists for it
      or the gap is closed by actually running the call now.
- [ ] Step 0 — vectorized-helper usage **actually executed** (or confirmed
      unavailable) — planning to use `detect_missingness_gates`,
      `detect_value_based_gates`/`summarise_value_gates`, and
      `detect_block_conflicts_batch` is not sufficient; state the actual
      row counts/output each one produced. Having built or referenced a
      helper function earlier in a session is not evidence it was run for
      *this* step — if a specific gate/conflict question arises mid-review
      (e.g. "does variable X's value gate variable Y?"), check whether an
      existing vectorized helper already answers it before hand-rolling a
      one-off crosstab or correlation check.
- [ ] Step 1 — datamap discovered, loaded with `read_datamap_csv()`
- [ ] Step 2 — survey data loaded
- [ ] Step 2b — spec search performed (found, or explicitly confirmed absent)
- [ ] Step 3 — type review done, including the mandatory zero-rating/
      ordinal check (3a/3b/3c sub-steps addressed)
- [ ] Step 4a-4c — plumbing excluded, profiling identified, outcome
      confirmed. **(v3.20)** For every geography/demographic/firmographic/
      screener variable found, cite either `ddt_role = profiling` or the
      specific attitudinal-KPI exception reason, per variable — a blanket
      "judgment call"/"synthesised identically" deferral does not satisfy
      this line. If the final `profiling` count is 0, state why that is
      correct for this specific project (e.g. "no screener/demographic
      questions exist") rather than reporting it without comment.
      **(v3.20)** Also cross-check every variable whose own Step 3
      `reasoning` already names it a demographic/geographic category —
      every such variable must appear in the candidate list or have an
      explicit exception, regardless of its naming convention/ID range
      (do not scope this scan to obviously-screener-named IDs only).
      **(v3.20)** For every plumbing exclusion made via the Step 4a
      category-concept match or the self-declared-hidden rule (i.e. not a
      literal keyword-list hit), cite in `reasoning`: (1) the specific
      plumbing category matched (timing/duration, QC/attrition flag,
      panel/source/channel, URL-derived geolocation, version/build
      tracker, or sampling-plan/quota/weighting-group code) — or, if
      caught via the self-declared-hidden rule instead, the exact
      declaring phrase ("Hidden Question", etc.) — and why the title's
      meaning fits, and (2) the real-value corroboration actually pulled
      for that variable (the specific zero/near-zero-variance count, or
      the distribution shape observed) — "looks like plumbing" or
      "matches the category" without a cited real-value check does not
      satisfy this line. **(v3.20)** `scan_plumbing_candidates()` was run
      over the full datamap and `find_undispositioned_plumbing_hits()`
      returned empty — every title-level plumbing-pattern hit has an
      explicit `"Step 4a:"`-prefixed `reasoning` note disposing of it
      (excluded-with-evidence, or confirmed-not-plumbing-with-reason);
      citing the category rule's existence is not sufficient if this scan
      was never actually run for this project. **(v3.20)** If a spec file
      is present, `extract_spec_hidden_declarations()` was run over its
      text and `find_undocumented_spec_hidden_vars()` returned empty —
      every datamap variable with a plausible spec-declared hidden/
      derived-variable match has a `reasoning` note citing the spec quote,
      not a data-only inference standing in for it. **(v3.20)**
      `scan_profiling_candidates()` was run over the full datamap
      (`question_title`/`variable_label`/`reasoning`, not title alone)
      and `find_undispositioned_profiling_hits()` returned empty — every
      hit has `ddt_role = profiling`, a `"Step 4b:"`-prefixed exception
      note, or a `reconstruct`/`derived_gate` disposition.
- [ ] Step 4d — escape-code detection done; zero-result reason stated if
      applicable (not just reported as zero). **(v3.20)**
      `find_undispositioned_escape_hits()` was run after `scale_exclude`
      assignment and returned empty for every `ordinal`/`rating` variable.
- [ ] Step 4e — presence audit done (including the alias/renamed-helper
      check before declaring anything genuinely missing), or explicitly
      N/A (no spec). **(v3.20)** When a spec is present,
      `find_missing_spec_declared_variables()` was run and every name it
      returned was resolved to a confirmed alias or a genuinely-missing
      finding — not left unaddressed.
- [ ] Step 4f-4h — gate detection (full-datamap scans via
      `detect_and_triage_value_gates`, not a raw untriaged
      `detect_value_based_gates` call), secondary-gating-role check,
      reconstruction rules all done — including recursive tracing: every
      confirmed `derived_gate`'s *own* null pattern was itself searched
      for an upstream predictor (not just its downstream targets), and
      every `gate_confirmed_mechanism_unconfirmed` entry cites the search
      that was run, not just spec silence; every variable left with an
      "exact algorithm not fully recoverable" `reconstruction_rule` was
      checked against the within-block-vs-cross-block test above and
      reclassified to `ddt_role = outcome` if within-block (not left
      `reconstruct` by default). **(v3.20)** Every
      `routing_gates` manifest entry has a `gate_role_note` evidence
      record, every instance of a structurally repeated gate (e.g. one
      per loop index) was confirmed individually rather than by
      representative sample, and the manifest-vs-datamap `gate_role` diff
      (single-variable entries only; compound multi-variable conditions
      excluded) came back clean — any manifest-confirmed routing or
      derived gate not reflected as the matching `gate_role` in the
      datamap is an incomplete write-back that must be fixed before this
      line is checked off. **(v3.20)** `ledger_required_keys["gate_role"]`
      passed to `run_completion_audit()` was generated via
      `find_variables_needing_gate_role_check()`, not hand-typed.
      **(v3.21)** Cardinality/count gates were explicitly addressed, not
      silently skipped — this subtype has no mechanical detection (see
      the "Cardinality/count gates" note above) and nothing else in this
      checklist catches its omission. State explicitly, per multi-select
      battery with a plausible downstream dependency: either (a) the
      per-respondent selection-count feature was built and tested against
      every candidate dependent, with the result cited, or (b) why no
      battery in this project plausibly has a count-driven dependent
      (e.g. "no multi-select battery has any downstream question whose
      null pattern isn't already explained by a confirmed value/routing
      gate"). A checklist that reaches this line having never mentioned
      cardinality gates at all has not actually addressed this line.
- [ ] Step 4i — deterministic recode/collapse detection done.
      **(v3.22)** `T.scan_deterministic_recode_candidates(dm, df)` was
      run over the full datamap and real answer data (not only on pairs a
      reviewer happened to notice by name) and
      `T.find_undispositioned_recode_hits(scan_result, dm, block_classification=manifest['block_classification'])`
      (also re-run inside `run_completion_audit()`) returned empty — pass
      `block_classification` so pairs already covered by an existing Step
      6 `co_donation_unit` grouping are correctly excluded rather than
      double-flagged. Every confirmed pair (not already covered by a
      co-donation grouping) cites the determinism match rate/support, the
      directionality justification (which side collapses which, per
      "Resolving which side is which" in Step 4i), and confirmation that
      the Step 4g
      secondary-gating-role check was re-run on the reconstruct side — a
      bare "reclassified to reconstruct" without this evidence does not
      satisfy this line. Every defined-but-unobserved answer code on the
      source side was diffed against the achieved sample and individually
      classified as escape-code (safe `nan` fallback) vs. substantive
      coverage gap (must be named in `flagged_for_review` /
      `flagged_review_note`, not silently defaulted).
- [ ] Step 5 — parallel loop detection done
- [ ] Step 6 — block structure / gate-conflict detection done
- [ ] Step 7 — sequence groups identified
- [ ] Step 7a — `question_group` baseline default applied to every row.
      **(v3.21)** Verified mechanically via
      `T.find_blank_question_group_rows(dm)` (also re-run inside
      `run_completion_audit()`) returning empty — not merely "applied the
      default," which is a planning statement, not evidence.
- [ ] Step 8 — `flagged_for_review` populated with specific notes.
      **(v3.21)** Verified mechanically via
      `T.find_unflagged_missing_notes(dm)` (also re-run inside
      `run_completion_audit()`) returning empty — every `TRUE` row has a
      non-blank `flagged_review_note`.
- [ ] Step 9 — `validate_roles()`/`validate_gate_roles()`/
      `validate_scale_exclude_consistency()` all passed; gold
      datamap saved **and** the loaded Step-1 datamap path overwritten
      in place with identical content — re-read both files back from disk
      and confirm matching `ddt_role`/`gate_role` value counts (see the
      known-failure-mode warning in Step 9; do not skip this check)
- [ ] Step 10 — routing manifest JSON produced (always, even with zero
      findings), all six section keys present as `[]` if empty, every
      `derived_gates` entry has `mechanism_confidence` populated (not
      left blank); `build_manifest()` was used to assemble the manifest
      (not a hand-built dict) so `validate_derived_gates_schema()` ran
      automatically — do not hand-roll `derived_gates` entries with
      different key names (e.g. `variable`/`controls`); the required keys
      are exactly `gate_id`/`source_variables`/`gated_variables`/
      `gate_type`/`reconstruction_rule`/`mechanism_confidence`/
      `mechanism_confidence_note`, confirmed against ATHENA_package_v2_0_10's
      actual manifest reader — any other key names are silently ignored by
      ATHENA, not flagged
- [ ] Step 10 — every `loop_instances` entry explicitly sets
      `requires_identity_matching` (`true`/`false`, never omitted); any
      entry with `requires_identity_matching: true` or a populated
      `identity_variable` has a non-empty `instances` list with `id`/`slot`
      on every item; `build_manifest()` was used so
      `validate_loop_instances_format()` ran automatically — an incomplete
      entry does not error at synthesis time, it silently disables ATHENA's
      Change 8C cross-slot identity/duplicate check for that loop while its
      own QA report still shows `cross_slot_dup_violations: 0`
- [ ] Step 5/6 — `detect_indexed_reconstruction_dependencies()` was run
      over the finished datamap's `reconstruction_rule` column; every
      dynamic/indexed lookup family it returned (e.g. a MaxDiff-style
      `hItem{int(row.get('X'))}_N` pattern) has a matching
      `block_classification` entry with `recommendation: co_donation_unit`
      covering both the indexed content family and the indexing variable(s)
      — not just the content family alone — **and (v3.22)** citing that
      loop's `loop_id`/`stem` in `evidence` if it has a `loop_instances`
      entry with `loop_type: "content_is_identity"`
- [ ] Step 5/6 — `T.find_undispositioned_loop_co_donation_hits(
      manifest['loop_instances'], manifest['block_classification'])`
      **(v3.22)** returns empty — every `loop_instances` entry with
      `loop_type: "content_is_identity"` and `requires_identity_matching:
      false` (both the indexed-lookup subtype above **and** the
      parallel-attribute-family subtype, e.g. a DCM/conjoint task's
      per-attribute column stems — this function does not distinguish
      between them, since neither populates `instances`) has at least one
      `co_donation_unit` `block_classification` entry citing its
      `loop_id`/`stem` in `evidence` — **and (v3.22)**, whenever that
      entry also sets `response_variables` (e.g. `["DCM1_N"]`, the loop's
      own forced-choice/MaxDiff/rating pick variable), every listed stem
      is *also* cited in that same `evidence` field, not just the
      `loop_id`/`stem` — a loop can otherwise pass this check while still
      silently omitting the response variable from its actual
      `co_donation_unit`
- [ ] Step 5/6 — `T.find_undispositioned_parallel_family_candidates(dm,
      manifest['loop_instances'])` **(v3.22)** returns empty — every
      recurring label-signature cluster `detect_parallel_attribute_family_candidates()`
      finds by re-deriving candidates fresh from the datamap's own content
      (naming-convention-agnostic, no assumption about `stem_N`-style
      suffixes) has either been folded into a `loop_instances` entry (per
      the check above) or explicitly dismissed via a `"Step 5"` note in
      the cluster's own `reasoning` column for a coincidental,
      non-loop label reuse. Distinct from the check above: that one only
      re-verifies a `loop_instances` entry that already exists; this one
      catches a trigger-(b) battery that was never entered into
      `loop_instances` at all (the gap that originally let
      a real project's repeating per-brand task battery go undetected)
- [ ] Step 4b/6 — every variable matching the geographic-unit taxonomy
      (country, state/province, region, division, DMA, MSA, urbanicity,
      county, zip/postal code, territory, etc.) **and** passing the
      respondent's-own-location scope check (not a different entity's
      geography, e.g. markets/regions a company serves) is listed in
      exactly one `block_classification` entry with
      `recommendation: co_donation_unit` (v3.20) — regardless of whether
      derivation text was present or whether the variable is
      directly-asked vs. hidden/computed; any variable split out of the
      group for a documented gate-conflict reason, or excluded by the
      scope check, is noted as an exception in that entry's `evidence`,
      not silently omitted
- [ ] Step 9/10 — every `ddt_role == reconstruct` row's `reconstruction_rule`
      passed `validate_reconstruction_rule_format()` (run automatically
      inside `validate_and_finalize_datamap()`) — this confirms the
      `Plain English: ... Python: <expr>. Sources: ...` tagged structure is
      present *and* that the extracted `Python:` expression actually
      compiles, not just that it reads like a description of one. A rule
      written as prose after the `Python:` tag (e.g. "Python: X = lookup(Y)
      where Y in {...} -> 1 (label) ... i.e. X equals ...") is not valid
      Python and ATHENA will fail/null-out that variable in synthetic
      output even though the text looks complete to a human reader.
- [ ] Step 11 — all named summary sections stated (including Scale
      exclusions and Question groups, even if empty). **(v3.21)** Verified
      mechanically via `T.find_missing_step11_sections(report_text)` (also
      re-run inside `run_completion_audit()` once `report_text` is
      supplied) returning empty — not merely "covered the summary," which
      is a planning statement, not evidence that every required heading
      actually made it into the drafted report.
- [ ] Step 12 — all five human-review subsections addressed (12a-12e),
      even if a category is empty. **(v3.21)** Verified mechanically via
      `T.find_missing_step12_subsections(report_text)` (also re-run inside
      `run_completion_audit()` once `report_text` is supplied) returning
      empty — a category being genuinely empty still requires its heading
      to be present and say so explicitly; this check cannot be satisfied
      by omitting the heading.
- [ ] Step 9/13 — `T.run_completion_audit()` was called (not merely
      available) and completed without raising — once right after Step 9's
      save, and once more immediately before Step 13's report is written
      (that final call passing `report_text=` the drafted report),
      since edits made in between (e.g. late manifest fixes) can
      reintroduce the gaps it catches; a caught-and-ignored `ValueError`
      from it does not satisfy this item
- [ ] Step 3 (v3.18) — the final `run_completion_audit()` call's
      `step3_type_reclassification_completeness` check passed: every
      `categorical` question flagged by
      `detect_type_reclassification_candidates()` was either reclassified
      or has recorded `reasoning`, not merely surfaced and left untouched
      (the multi-escape-code failure mode)
- [ ] Mandatory evidence records (v3.18) — every `gate_role`,
      `reconstruction_rule`, `identity_variable`, and `precursor_scan`
      record this run was required to produce was logged to the project's
      `EvidenceLedger` via `run_gate_role_check()`/`run_reconstruction_check()`/
      `run_identity_tier3_scan()`/`run_precursor_scan()`, confirmed by
      passing `ledger=`/`ledger_required_keys=` to the final
      `run_completion_audit()` call and getting a passing
      `evidence_ledger_completeness` result — not merely hand-typed into
      the datamap/manifest with no corresponding mechanized call
- [ ] Step 13 — `ddt_review_<project>_<timestamp>.md` report file written
      to the project directory and its path stated to the user
- [ ] Step 14 (v3.19) — post-write self-review performed: the saved
      report file and `EvidenceLedger` were re-opened fresh from disk (not
      from memory) and cross-checked against the gold datamap/manifest;
      any discrepancy found was corrected, not merely noted; the report's
      "Self-review" subsection states what was checked and whether
      anything was corrected (including "none found" if nothing was wrong)

A run with any unchecked, unexplained line above is not complete.

---

# Regression safety net — golden-trace tests for detectors (maintainer practice)

This section is about maintaining `ddt_review_toolkit.py` itself, not
about any one project review — check it whenever the toolkit or this
file's detector-calling instructions change, not on every project run.

The 0-vs-3-cluster discrepancy that motivated the no-workarounds rules
above was only caught because a human compared a live run's logged output
against a rerun; nothing in the toolkit or this skill would have caught a
detector silently changing its answer on its own. The existing 13-test/
21-check adversarial harness built for
`detect_parallel_attribute_family_candidates()` (see CHANGELOG.md, the
phase-shift-truncation/whole-signature-erasure entry) is the model to
extend, not a one-off: maintain a small, fixed "golden" set of synthetic
datamap fixtures per detector this skill treats as a hard completeness
gate (at minimum: `detect_parallel_attribute_family_candidates()`,
`detect_value_based_gates`/`detect_missingness_gates`,
`run_completion_audit()`'s own sub-checks), each paired with its known
correct output (exact cluster/candidate count and identities, not just
"returns something").

Rerun this fixture suite, unchanged, whenever `ddt_review_toolkit.py` is
edited for any reason, and whenever this file's instructions for calling
one of these detectors change. A result that does not exactly match a
fixture's golden output is a hard stop on using that detector against a
real project until the mismatch is explained — treat it with the same
weight as a failed `run_completion_audit()` call, not as a secondary
nice-to-have. Add a new fixture (not just a patch to an existing one)
every time a real-project incident reveals a case the current fixtures
didn't cover — the birth-year profiling-term gap and the two silent
data-loss bugs in CHANGELOG.md are both examples of exactly this kind of
case, and both should have a corresponding permanent fixture going
forward, not just the one-time manual validation already recorded there.
