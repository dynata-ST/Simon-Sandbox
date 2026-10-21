---
name: ddt-review_session_A_v4.01
description: >
  SESSION 1 of 2. Pre-synthesis review for the ATHENA-TANGO pipeline. Extends ddt-review's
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

# Workflow

**Every numbered step below (0-13, including lettered sub-steps like 2b,
3a-3c, 4a-4h, 7a) is mandatory — none are optional best practices, and
none may be silently skipped.** This is not a stylistic preference: this
skill has already had two steps silently produce nothing on a real
project run (escape-code detection, because an earlier step's gap went
unnoticed; report writing, because the step was missing from the
document entirely) and both failures went undetected until a user caught
them well after the run was declared complete. Treat that history as the
default risk on every future run, not a one-time fluke.

Concretely, this means:
- **A step producing zero findings is not automatically evidence the step
  was executed correctly** — it may equally mean the step (or a step it
  depends on) was skipped, misapplied, or starved of valid input by an
  upstream gap. Before reporting a zero result for any step, explicitly
  state *why* it's zero (e.g. "scanned and confirmed none exist") rather
  than just reporting the number.
- **Steps with an explicit "mandatory check" callout (e.g. Step 3, Step
  4d) must be answered explicitly in your summary** — do not let them
  pass silently just because the surrounding narrative moved on.
- **The only steps that may legitimately be skipped are the ones
  explicitly marked conditional in their own heading** (Step 2b "optional
  — check every time, never assume," the no-spec statistical fallback,
  Step 4e's presence audit "only when a spec is available") — and even
  these require you to state that you checked and found the precondition
  absent, not simply omit any mention of them.
- **Do not declare a run complete until every step in the checklist at
  the end of this document (after Step 13) has been explicitly
  confirmed**, not assumed.

## 0. Plan before executing: budget for the vectorized helpers

Before starting manual/LLM review, check whether `tango.corr.missingness_gates`,
`tango.corr.value_gates`, `tango.prep.roles_v2`, and
`tango.prep.type_candidates` are available in this environment, and
**plan to run them as an early batch pre-screen**, not as an afterthought
discovered mid-Section-3/4/6. On a datamap of any real size (hundreds of
variables or more), running these vectorized/candidate passes first —
then only manually verifying/confirming the candidates they surface —
is expected to run roughly **3x faster** than testing every column pair,
block pair, or Step-3 reclassification target one at a time by hand.
This is a planning decision, not an optional nice-to-have: state in your
opening summary which of these helpers you will use and at which step,
before beginning the manual passes. Manual confirmation against the
mandatory checks (sample-size guard, item-level unpacking, upstream
tracing, Type 3/4b/5a/5b checks, and Step 3's rating-vs-ordinal rules)
is still required for anything the pre-screen surfaces — these functions
narrow *what* to check by hand, they do not replace the checking itself.

**Plan for the triage step up front, not as a reaction to noisy output.**
On a helper-heavy survey (many derived/hidden-variable lineage chains), a
*raw* `detect_value_based_gates` scan across the whole datamap routinely
returns tens or hundreds of thousands of candidate rows before any
filtering — this is expected, not a sign something is wrong, but treating
it as "the thing to look at" wastes the step. State in the same opening
plan that you will call `tango.corr.value_gates.detect_and_triage_value_gates`
(which runs `detect_value_based_gates` and `triage_candidate_gates` as a
single call) for the full-datamap scan, rather than planning to look at
`detect_value_based_gates`'s raw output directly and only reaching for
the guard pipeline after finding it noisy. See Step 4f for the full guard
pipeline this wraps, and `classify_hub_predictors` for triaging the
`"unregistered_hub"` bucket it returns.

**Checking availability means attempting the import, not running the
package's full test suite.** If you do run the test suite as a broader
sanity check and it surfaces a pre-existing failure unrelated to this
project's datamap/data (e.g. a package-level bug in an unrelated helper),
that is out of scope for this skill: do not attempt to fix it, do not let
it block or pause the review, and note it once in your summary as an
environment observation rather than a skill finding.

**On densely-gated surveys (many batteries sharing the same upstream
gate), raw pairwise `value_gates`/`missingness_gates` output can explode
into tens of thousands of noisy candidate pairs** (every pair of batteries
co-routed by one shared gate looks like a spurious mutual gate). When this
happens, cluster columns by their missingness bit-signature
(`isna()` pattern per respondent) first — columns sharing an identical
null pattern are co-routed by construction, collapsing the search from
every pair to a much smaller number of clusters.

**Do not trade completeness for speed when doing this.** An exact-bitmask
clustering pass alone can miss a real gate relationship that has a few
noisy/exception respondents (data-entry errors, partial non-response)
breaking an otherwise-identical null pattern — those would fall between
clusters instead of inside one. Clustering is only a reorganization of the
search, never a substitute for coverage: every column must still end up
checked, either because it landed in a cluster or because a supplementary
near-match pass (e.g. a phi-correlation/agreement-rate check between
cluster representatives, and between each small/singleton cluster and its
nearest neighbors) confirms it does not belong with any other cluster.
If you cannot run the full pairwise check for performance reasons, you
must still run the near-match supplementary pass on every cluster
boundary before treating the clustering result as exhaustive — never
report clustering output alone as if it had the same coverage as the full
pairwise test.

**Also run a self-documenting label scan as part of this same planning
batch.** Many survey datamaps describe their own derivation/routing logic
directly in `question_title`/`variable_label` text — a simple regex for
phrasing such as `"Set \w"`/`"computed from"` (derivation), `"You
(indicated|mentioned) that"` (routing-gate conditions), and `"[pipe:
...]"` (pipe-dependencies) typically runs in well under a second on a
datamap of several hundred variables, and can surface the majority of
real derived-variable, routing-gate, and pipe-dependency candidates
faster than either the vectorized pre-screen or manual reading. Treat
this as another candidate source to triage before Section 4, alongside
`missingness_gates`/`value_gates` — **never as a final answer on its
own.** Every candidate this scan produces still requires the same
data-validation step described under "Triangulation" above (crosstab the
claimed source/condition against the claimed dependent variable or
derived flag) before being recorded as confirmed.

**Survey documentation quality varies widely from project to project, and
you will not know in advance which kind you have.** Some projects carry
accurate, detailed self-documenting labels; others have stale, vague, or
flatly wrong labels (copy-pasted from a prior wave, edited in the
platform but never updated in the label text, or simply absent). Labels
— like the clustering/pairwise statistical scans above — are a *detection*
aid only, useful for finding candidate gating/looping/derivation patterns
quickly and cheaply. They carry no more evidentiary weight than any other
candidate source, and specifically carry **less** weight than a direct
data crosstab, because label text can drift from what the survey platform
actually implemented while data cannot. Treat a confident-sounding label
with exactly the same skepticism as a weak statistical signal — both are
inputs to Phase 2 confirmation, neither is a substitute for it.

**Resuming a run after an interruption or context compaction: re-derive
the open-items list from full history, never trust the latest summary
alone.** Any handoff/compaction summary is a lossy compression of what
actually happened — it can and will silently drop previously-identified
open items, especially ones mentioned once in passing and not carried
into every subsequent summary. Before resuming execution (building or
trusting a todo list, declaring a step "done", etc.), scan the *full*
available session/checkpoint history for every prior mention of
candidate findings, open questions, "not yet confirmed," "flagged for
review," or "pending" items — not just the most recent summary's
explicit next-steps list — and reconcile them into one authoritative
open-items list before proceeding. Treat a mismatch between what the
latest summary says is "remaining" and what earlier history actually
shows as a signal to re-audit, not as something to resolve by assuming
the newer summary is complete. (Observed in practice: a compacted
summary carried forward only two of six candidate gates a prior
checkpoint had explicitly flagged as "identified but not yet traced"
(`Q80`/`Q81` and `Q33`/`Q34`, but silently dropped `Q25`/`Q26`/`Q27`,
`Q22`, and `Q35`) — execution proceeded as if the smaller list were
complete until an older checkpoint was re-read and the gap surfaced.)

**Execution cadence: write and run the per-project analysis script in
large step-batches, not after every small addition.** The vectorized
pre-screen above (`run_full_prescreen` / `detect_and_triage_value_gates`)
is a one-time cost per run, but on a datamap of several hundred variables
it can still take several minutes of wall-clock time. If the script is
re-executed from scratch after every incremental edit (e.g. adding one
Step 3 rule, then rerunning to add one Step 4 rule, then rerunning again),
that cost is paid repeatedly for no benefit — write as much of Steps
3-13's logic as you can reason through from already-seen output before
the next full execution, and expect to run the complete script only a
handful of times per project, not once per step.

**When you do need to inspect Step 0's candidate tables repeatedly while
making Steps 3-8 decisions, cache them to disk as plain CSVs, not as an
opaque serialized blob.** Immediately after the first `run_full_prescreen`
call, write each returned table to its own CSV (e.g.
`work/_prescreen_<project>/<key>.csv`, plus a small manifest listing row
counts) and have the script check for that folder on subsequent runs,
loading from it instead of recomputing. This keeps the cache
human-inspectable and consistent with every other artifact this skill
produces (all CSV, never pickle), and makes it obvious during cleanup
that the folder is a disposable intermediate, not a required output.
Delete the `_prescreen_<project>/` folder once the gold datamap has been
validated and saved (Step 9) — it must never be mistaken for one of this
skill's documented deliverables (datamap, manifest, report).

**Checkpoint full working state after every step, not just Step 0's
prescreen tables.** The prescreen-cache convention above (CSV, never
pickle, disposable before Step 9) extends to every step's output, not
only Step 0's candidate tables. After each numbered step produces a
durable result (a confirmed finding list, a reclassification decision, a
co-donation/block-conflict table, a gate list, etc.), write it to
`work/_checkpoint_<project>/<step_id>_<key>.csv` (or `.json` for
non-tabular state, e.g. a dict of decisions) before moving to the next
step. This is what makes re-running the script after a small downstream
edit cheap: the script should load every prior step's checkpoint instead
of recomputing it, and only re-run the step(s) actually affected by the
edit forward from there. Treat a step that cannot be resumed from its own
checkpoint (because nothing was written, or because the checkpoint omits
something the next step needs) as an authoring gap in that step, not an
acceptable one-off. Like the prescreen cache, delete the entire
`_checkpoint_<project>/` folder once the gold datamap and report are
validated and saved — it is scratch state, never a deliverable.

**This checkpointing requirement includes the live, mutable datamap
itself, not only decision/candidate tables.** A prior run's in-place
datamap write was corrupted mid-step by an unrelated encoding bug
(`UnicodeEncodeError` from a manual file write), and because no snapshot
of the *enriched `dm` DataFrame itself* existed between Step 1 and the
point of corruption, recovery required manually replaying every step's
reasoning from checkpoint/log history instead of simply reloading the
last good state — a multi-hour detour that a cheap, mechanical snapshot
would have avoided entirely. After every mandatory step or sub-step
applies its mutations to `dm` and the row/variable-count assertions for
that step pass, call `save_step_checkpoint(dm, project, step_id,
work_dir, expected_rows=..., expected_vars=...)`
(`ddt_review_toolkit.py`) rather than checkpointing only that step's
findings table. This writes the full current `dm` to
`work/_checkpoint_<project>/dm_after_step_<step_id>.csv` (the same safe
`to_csv(path, index=False)` pattern used everywhere else in this skill —
never a manual file handle) and atomically updates
`work/_resume_state_<project>.json` (temp-file-then-replace, never a
direct in-place overwrite of the state file itself) recording
`last_completed_step`, `checkpoint_path`, `row_count`, `var_count`, and a
timestamp. See Step 1 for how a later run detects and uses this on
resume. Like the rest of `_checkpoint_<project>/`, both the per-step
datamap snapshots and `_resume_state_<project>.json` are scratch/resume
state — delete them once the gold datamap and report are validated and
saved (Step 9), never treat them as a deliverable.

**Debug and verification probes must read the latest checkpoint
directly — never re-run or `exec()` the full script, or a slice of it,
to reach a mid-run state.** When you need to inspect or spot-check
something mid-run (confirm a count, re-check one row, test a helper's
output against already-computed data), write a small standalone snippet
that loads the relevant checkpoint file(s) from
`work/_checkpoint_<project>/` and operates on that — do not re-execute
upstream steps (even "just to be safe") to regenerate state you already
checkpointed. Re-running the whole script for a one-line check pays the
full upstream cost (including any slow helper calls) for no new
information, and risks silently diverging from the state you meant to be
inspecting if anything upstream has since changed. If a probe reveals the
checkpoint itself is stale or wrong, fix and re-checkpoint the step that
produced it — do not route around a bad checkpoint by re-deriving from
scratch inside the probe.

**Two-session scheduling note.** The three slow helpers that Step 0 launches —
`run_full_prescreen`, `detect_and_triage_value_gates`, and
`detect_block_conflicts_batch` — are independent of each other and can be
forked as background processes simultaneously using `launch_parallel_prescreens.py`
(in the project's `scripts/` directory). Write each result to a
`StepCheckpointManager` entry immediately on completion so it can be loaded
without recomputation if Session A is interrupted and resumed. Within Session A,
`run_full_prescreen` and `detect_and_triage_value_gates` are needed by Steps 3-4g;
`detect_block_conflicts_batch` is only needed in Step 6, which belongs to Session B.
Cache its output to disk now so Session B can load it from the checkpoint
directory path referenced in the handoff. Do NOT re-run it at the start of Session B
— load from the cached checkpoint instead.

**Launch slow helper calls in the background as soon as their inputs are
ready, and keep authoring the next step while they run.** Calls such as
`scan_deterministic_recode_candidates`, `detect_block_conflicts_batch`,
or any other helper that takes on the order of 30+ seconds should be
kicked off (e.g. as a background process writing its result to a
checkpoint file) the moment their required inputs exist, rather than
called synchronously and waited on. Use the time this frees up to write
or reason through the next step's logic from already-seen output, then
join on the background result (reading its checkpoint) when you actually
need it. This is strictly a scheduling optimization — it must not change
what gets checked or in what order findings are confirmed; every
mandatory check this skill requires still applies in full once the
result is in hand.

**Mandatory step log — write as each step runs, not reconstructed at the
end.** Before beginning Step 1, create `work/_step_log_<project>.jsonl`
(append-only, one JSON object per line). Immediately after every call to
a `detect_*`/`find_*`/`scan_*`/`run_*` helper this file names as required
for a step, append one line recording: the step/sub-step id (e.g.
`"5"`, `"4b"`), the exact helper called, a terse summary of its raw
return value (a count and, for anything other than a clean empty/pass
result, the actual values — e.g. `"3 clusters"` or `"0 clusters"`, not
just "ran successfully"), and the disposition/action taken as a direct
result. This is a factual record of what actually happened, not a plan or
a narrative — keep free-form investigation, hypotheses, and reasoning in
your normal working output instead of in this file, so the log stays
terse and mechanically diffable: a step whose log line's disposition
doesn't follow from its own recorded return value is visible on
inspection, exactly the gap that let a Step 5 call recorded as returning
0 clusters coexist with a disposition covering 346 variables on a past
run. A step with no corresponding log line has not been shown to have
run its required helper at all — treat a missing line the same as a
failed check at Step 13/14, and do not backfill log lines from memory
after the fact.

## 1. Discover and load the datamap (required)

**Before doing anything else, check for a resumable run.** Call
`load_resume_state(project, work_dir)` (`ddt_review_toolkit.py`). If it
returns a state (not `None`), read the datamap snapshot at its
`checkpoint_path` instead of the discovery steps below, and verify
`len(dm) == row_count` and `dm["variable_id"].nunique() == var_count`
against the values recorded in that state — if either check fails, treat
the checkpoint as untrustworthy and fall through to a normal fresh start
(do not silently trust a checkpoint whose own recorded counts don't
match its file). If the checks pass, tell the user you are resuming after
`last_completed_step` and continue the workflow from the step after it —
every earlier step's disposition is already present in the loaded `dm`
and must not be re-applied. If `load_resume_state()` returns `None` (no
prior run, or a completed run already cleaned up its checkpoints),
proceed with the normal discovery/load below.

Ask the user which project to review. List candidate datamaps:
```
find . -name "datamap_ddt_typed_*.csv" -o -name "gold_datamap_*.csv"
```
**Prefer `datamap_ddt_typed_*.csv` over a raw/pre-typing `silver_datamap_*.csv`**
when both exist for the same project — the former is already the output of
Pass 1 heuristics (`assign_ddt_types()`/`assign_ddt_roles()`) run against
the latter, so starting from it avoids redoing that pass. Only fall back to
a raw silver datamap, or run Pass 1 yourself, if no `datamap_ddt_typed_*`
file exists yet.

Load the chosen file in full — this is a **separate artifact from the
survey data loaded in Step 2**, not an alternate name for it. The datamap
is metadata *about* the survey's variables, one row per variable/answer
code, carrying `question_id`, `question_title`, `variable_id`,
`variable_label`, `answer_code`, and `answer_label` (see "Datamap schema"
above) — i.e. the actual variable and value **names/labels**, not just
IDs. Every later step (type review, role/gate review, reconstruction-rule
authoring) reads and writes against this loaded datamap; nothing after
this point should re-derive variable meaning from the survey data file
alone.

**IMPORTANT: Always load the datamap with
`tango.prep.io_utils.read_datamap_csv()` — never a bare `pd.read_csv()`,**
including in ad hoc/scratch analysis during this review, not just the
final save. A bare `pd.read_csv()` silently converts the literal string
answer label `"None"` to `NaN`, corrupting any variable that has a real
"None"-labeled answer option. This applies every time the datamap is
loaded anywhere in this workflow, not only at Step 9's save.

```python
from tango.prep.io_utils import read_datamap_csv
dm = read_datamap_csv(typed_path)
```

## 2. Load survey data (required)

```
find <project_dir> -name "silver_survey_data_*.csv" -o -name "bronze_survey_data_*.csv" -o -name "gold_survey_data_*.csv"
```
Load the most recent silver (preferred) or bronze file. Use it throughout —
for type validation, null-pattern crosstabs, correlation tests, and
collision/violation rate checks. Never make a gate, block, or loop claim on
labels/naming alone if the data can confirm or refute it.

## 2b. Load survey spec (optional — check every time, never assume)

```
find <project_dir> \( -iname "*questionnaire*" -o -iname "*spec*" -o -iname "*survey*" \) \( -name "*.xlsx" -o -name "*.docx" -o -name "*.md" -o -name "*.txt" \)
```
If found, load it with `tango.prep.io_utils.find_spec_file()` /
`load_spec_text()`. If **not** found, proceed — this skill must work
without one — but note in your summary and in `flagged_review_note` which
checks could not be run at full confidence as a result (see "Behavior with
and without a survey spec" above).

**A found-but-empty (0-byte, or whitespace-only after loading) spec file
is treated the same as not found.** Do not error, and do not treat it as
"spec available" for the purposes of the Type A/4e checks that require
spec text — proceed under the no-spec path and note in the summary that a
spec file existed but contained no usable text.

**The spec is advisory for routing confirmation and authoritative for
derivation formulas — but this is a default, not an absolute.** When a
spec statement is clear and unambiguous, and the data shows something
different that is *also* clear and unambiguous (not a small/noisy
residual, not a garbled or truncated spec clause), trust the data — for
gate existence, for the exact gate value/cutpoint, and for derivation
formulas alike, not only for "whether a gate exists." Still record the
conflict in `flagged_review_note` (it may indicate the fielded survey
deviated from this draft of the spec, or a genuine data quality issue) —
but the datamap and manifest should reflect what the data actually does,
not what an unambiguous-but-apparently-superseded spec clause claims.
This is the same standard already required for derivation claims in Step
4h below: a semantic/spec claim becomes trustworthy once it is checked
against data and either reproduces it exactly or doesn't — act on the
strong, deterministic signal; only escalate genuine ambiguity (a vague
spec clause, a small-n residual, a garbled routing sentence) rather than
every spec/data difference automatically.

**"Small/noisy" has a numeric bar — it is not an open-ended judgment
call.** Every other data-vs-ambiguity threshold in this document is
quantified (e.g. the phi≥0.90/n≥10 gate-detection bar in Step 4f/4g); this
one is not exempt. A residual is "small/noisy" — and therefore does NOT
qualify as "clear and unambiguous data" under this rule — only if it
affects fewer than 10 respondents, or less than 1% of the relevant
eligible base, whichever is larger. A residual meeting or exceeding this
size is, by definition, clear and unambiguous data evidence here: trust
it and do not fall back to "genuine ambiguity" merely because the spec
also seems clear. When invoking this rule, state the actual respondent
count and percentage of the eligible base the residual represents — a
bare assertion of "small/noisy" or "genuine ambiguity" with no cited
count or percentage is not acceptable and must be redone with the actual
figures. **Numbering caution:** never
assume a spec's question numbers map 1:1 to the dataset's `Qxx` variable
IDs — verify alignment by content/wording (e.g. cross-referencing
`question_title`) every time, especially for a draft or non-final spec.
**Specs can themselves be internally broken, not just absent or
conflicting with data** — duplicate/reused question numbers, and
truncated or visibly garbled routing/derivation clauses, are real
failure modes of draft spec documents. Apply the same systematic,
every-candidate discipline to reading the spec that Step 4f already
requires for data-pattern testing (a spec that is merely *present* does
not guarantee a human or Claude read it exhaustively — the documented
failure mode is inconsistent exhaustiveness, not missing information);
when the spec text itself is incomplete or self-contradictory, say so
explicitly in `flagged_review_note` rather than silently picking one
reading.

**The spec describes the designed questionnaire, not necessarily what was
fielded or what is in this dataset.** It commonly covers multiple tracks,
segments, or waves (e.g. alternate modules shown to different respondent
populations), and a given project's data may only ever contain one of
them. A variable the spec discusses at length — full question text,
answer codes, routing clauses — can legitimately be entirely absent from
the datamap and survey data: it may never have been fielded to anyone in
this population, or an upstream step may already have removed it as
genuinely out of scope (e.g. a whole module exclusive to a track/segment
this dataset doesn't contain). **The datamap and survey data in front of
you are always authoritative for what this review covers; the spec is an
aid for interpreting their content, not a checklist of variables that
must be present.** Before asserting anything about a spec-named variable
(including that it will appear fully null, is gated, or needs handling of
any kind), confirm it actually exists in the currently loaded datamap.
See the explicit-routing-gate guard in Step 4f for how this applies to
gate detection specifically.

## 3. Type review

Same as v1. Review variables typed `categorical` or `rating`; do not
reclassify `multi_select`, `numeric`, `binary`, `ranking`, or `datetime`.
Always inspect `(answer_code, answer_label)` pairs together — code order
must match semantic order. `rating` = quasi-numeric scale you'd average
(importance, agreement, satisfaction, likelihood); `ordinal` = ordered
categories you'd never average (brackets, tiers, buckets). Ignore
platform-specific display-logic tags in answer labels — they are
formatting, not semantic content.

**Segmentation typing batteries** (e.g. "To what extent does this
statement describe your organisation?" with Perfectly/Somewhat/Barely/
Does not describe) are `rating` — they are agreement scales where means
are computed. Do NOT downgrade to `ordinal` just because the battery has
few scale points or feeds a segmentation algorithm. The algorithm treats
the codes as numeric inputs (weighted sums, predicted probabilities),
which confirms they are measurement scales.

**Mandatory check — do not skip even if Pass 1 already looks done:**
Pass 1's heuristic (`tango.prep.types`) never assigns `ordinal` or
`rating` on its own — it only ever emits `numeric`, `categorical`,
`binary`, `multi_select`, `text`, or `datetime`. If the input datamap has
**zero** `ordinal`/`rating` variables, that is not evidence the survey has
no rating/ordinal scales — it is a signal that this retyping step has not
happened yet and must be done now. Scan every `categorical` variable whose
answer codes are sequential integers (e.g. 1-5, 1-7, 0-10) for Likert/
rating or ordered-bucket structure before concluding this step. Skipping
this scan silently empties out Step 4d below (escape-code detection has
nothing to check if no variable is typed `rating`/`ordinal`), so a missed
retype here is a missed escape-code finding there too — always do this
scan, never rely on Pass 1's type column as given.

**Guard — don't reclassify open-end write-in sub-rows along with their
parent scale.** When you reclassify a `categorical`→`rating`/`ordinal`
at the question_id (block) level in bulk (e.g. one `.loc[mask, ...]`
assignment across every row sharing that `question_id`), check first for
"Other (please specify)" write-in sub-rows — typically `variable_id`
ending in `oe` (open-end) with `question_type == 'text'` and a blank
`answer_label`. These rows are genuine free text, not part of the
ordered/measurement scale, and must stay `text` even though they share
the parent `question_id`. Filter them out of the reclass mask (or
restore them afterward) — a block-level bulk reclassification will
otherwise silently overwrite them.

### 3a. Reclassification rules

- **categorical → ordinal**: frequency, intensity, range brackets, size
  tiers — only if code order matches semantic order.
- **categorical → rating**: Likert-style measurement scales (e.g. 1–10
  importance, 0–10 NPS).
- **categorical → binary**: exactly 2 answer codes (Pass 1 miss).
- **rating → numeric**: codes span ≥ 20 distinct values, labels echo
  code values (respondent-entered numbers, not scale selections).
- **rating → ranking**: `_Order` suffix with sequential integer labels
  (survey platform presentation order metadata).
- **rating → ordinal**: ordered but not a measurement scale.
- **rating → categorical**: unordered, or codes don't match semantic
  order (e.g. "would not need" option breaking linearity).

If a survey spec was loaded, cross-reference:
- Spec says "numeric boxes" / "text boxes" → `numeric`
- Spec says "ranking exercise" / "drag and drop" → `ranking`
- Spec says "dropdown list" with no intrinsic order → `categorical`

Before doing this one-by-one on a large datamap, you may run
`tango.prep.type_candidates.detect_type_reclassification_candidates()` to
surface the highest-priority `categorical` questions whose code/label
structure looks scale-like. Treat its output exactly the way Step 4f
treats `detect_and_triage_value_gates`: a candidate list that narrows what
to inspect first, not a substitute for checking the real answer-code order
and semantic meaning yourself before retyping anything.

> ⚠️ **Known failure mode — every candidate must reach an explicit
> disposition.** A real run left an entire battery (a 1–5 agree/disagree
> scale with two escape codes, e.g. "Don't know" and "Not applicable")
> typed `categorical` with no `reasoning` recorded at all — it was never
> evaluated by this step, because `detect_type_reclassification_candidates()`'s
> helper only tried removing *one* escape-labeled code at a time before
> checking for a consecutive run, so any battery with 2+ escape codes
> could never reduce to a consecutive run under any single-code removal
> and was silently never surfaced as a candidate. **This specific root
> cause is fixed as of
> v3.18** (the helper now tries dropping all escape codes together first),
> but do not rely on the fix alone: `T.run_completion_audit()` now also
> re-runs `detect_type_reclassification_candidates()` as a second,
> independent safety net and hard-fails if any candidate's question has
> neither been reclassified nor received recorded `reasoning` — i.e.
> reached no explicit disposition. A candidate surfacing in printed output
> during this step is not a substitute for actually retyping it or writing
> down why you didn't.

### 3b. Type examples

**Reclassify:**

| variable_id | answer_code → answer_label | Correct type | Why |
|---|---|---|---|
| QB80 | 1→"Not at all important" … 10→"Extremely important" | `rating` | Measurement scale with labeled endpoints |
| QS80 | 1→"Less than 20/day" … 7→"5,000+/day" | `ordinal` | Range brackets, not a scale |
| QD50 | 1→"Ordinary car" … 6→"Detached trailer" | `categorical` | Vehicle types — no single ordered dimension |
| Q7 | 1→"$1M–2.5M", 2→"$100K–250K" (alphabetical!) | `categorical` | Codes don't match semantic order |
| QA102r1 | 0→"0", 1→"1", … 100→"100" | `numeric` | Grid with self-labeled codes — respondent-entered |
| dText_Orgn | 1→"organisation", 2→"organization" | `binary` | Exactly 2 codes → `binary` |

**Should NOT be reclassified:**

| variable_id | Current type | Why keep |
|---|---|---|
| QA70r1 | `rating` (1→"Not important" … 5→"Extremely important") | True Likert importance scale — you'd compute means |
| QS100 | `ordinal` (1→"Less than 25" … 7→"More than 5000") | Volume brackets — you'd never average these codes |
| QP10r1 | `rating` (1→"Perfectly describes" … 4→"Does not describe") | Agreement/descriptiveness scale — algorithm computes weighted sums of these codes |

On a long candidate list, the helper above is still useful here even when
you expect to reject many hits: it surfaces generic code/label patterns
that deserve a human look, then you apply these examples/rules to decide
which candidates are true `rating`/`ordinal` cases and which stay
`categorical`.

### 3c. Datetime detection among `text` variables

- *Layer 1 — variable ID heuristic:* reclassify `text` variables with
  IDs matching: `date`, `start_date`, `end_date`, `timestamp`,
  `datetime`, `created`, `completed`, `submitted`, `interview_date`,
  `dob`, `birth_date`, `*_dt`, `*_ts`.
- *Layer 2 — survey data sampling:* Using the survey data loaded in
  Step 2, sample ≤50 rows of each remaining `text` variable and try
  `pd.to_datetime(values, errors='coerce')`; if ≥80% parse → `datetime`.
- Apply the reclassification with `T.set_type(dm, qids, "datetime", reason,
  allow_text_source=True)`. This is the one Step 3 case targeting rows
  still typed `text`, so the call must pass `allow_text_source=True` or it
  will silently no-op (see Step 9 note on `run_completion_audit()`).

## 4. Role and gate review

If `ddt_role`/`gate_role` exist, review every assignment. If absent, add
them with heuristic defaults first (`tango.prep.roles_v2.assign_ddt_roles()`,
`assign_gate_roles()`), then review every value — heuristics never assign
`reconstruct` or a non-`none` `gate_role`; those require this review.

### 4a. Exclude survey plumbing first

Look for: response timing / presentation-order metadata, routing dummy
variables, respondent IDs (→ `identifier`, not `excluded`), status/session
metadata, URL/panel parameters, open-text fields, and any variable present
in the datamap but absent from the spec (when a spec exists).

**This project's survey may or may not come from Decipher/Forsta.** If it
does, the `decipher-patterns.md` file in this skill's own folder documents
that platform's specific naming conventions (`_Order`/`_Timer` suffixes,
`d`-prefixed dummies, `{@...@}` formatting tags, etc.) — check the survey
platform before applying any of it, and treat it purely as an optional,
conditional reference, never a default assumption. For any other platform,
rely on the platform-agnostic signals above instead: does the variable
contain any respondent-generated information at all? Is it referenced in
the spec as a real question, or only as internal plumbing?

**Scan `question_title`/label text for plumbing *categories* — do not
rely on `variable_id` naming conventions, and do not rely on literal
keyword string-matching alone.** Survey-platform operational metadata is
not always obviously named at the variable/column-ID level, but its
*title* text usually conveys one of a small number of recurring
*concepts*. Recognize membership in these categories semantically (does
this title's meaning fit the category, even if it uses different words
than any example below?), not by requiring an exact substring match
against a fixed list:
- *Timing/duration paradata* — interview or per-item response timing,
  expressed in any unit or phrasing: "LOI", "length of interview",
  "duration", "seconds", "Total Interview Time", "Time data"/"data node".
- *Quality-control/attrition flags* — participant status, straightlining/
  speeding, termination/removal flags: "status", "QC flag", "quality
  flag", "flag", "speeder"/"racer", "overquota", "terminated", "reason
  for removal".
- *Panel/source/channel metadata* — "Participant source", "Channel
  information from the survey URL", "list=".
- *Server/URL-derived geolocation* (not asked directly of the
  respondent) — "Country from URL".
- *Survey-build/version trackers* — "project Version", "stub ...
  qualifying", numbered "Change N" revision logs.
- *Sampling-plan/quota/weighting-group codes* — internal cell/stratum/
  rep-vs-boost punches used to manage sample composition, not a
  respondent-facing question: "rep/augment/oversample punch", "sample
  cell", "quota group", "stratum code", "weighting group".
None of these are real respondent answers even though they can look
superficially like ordinary categorical/numeric questions once typed.

**A `question_title` that explicitly self-declares as non-respondent-
facing is a category-agnostic red flag, independent of which category (if
any) it matches above.** Phrasing like "Hidden Question", "Hidden:", "Programmer
use only", "Do not display", or "System variable" is the platform itself
telling you this was never shown to a respondent — treat any such title
as a plumbing candidate requiring the same real-value verification below,
even if it doesn't fit neatly into one of the six named categories (e.g.
a "Hidden Question" titled only "Rep/augment/oversample punch" is sampling-
plan plumbing that doesn't literally say "quota" or "source", but the
"Hidden Question" prefix alone is sufficient grounds to investigate it).
Do not wait for a category match before investigating a self-declared-
hidden title — the self-declaration is itself the signal. As
a mechanical starting point (not a ceiling), sweep every `question_title`
for the illustrative terms above plus `source`, `channel`, `time`,
`dropout`, `track`, `version`, `node`, `quota`, `url`, and
`record`/`identifier` candidates — but then also ask, independently of
string overlap, "does this title's *meaning* belong to one of the six
categories above, or does it self-declare as hidden/non-respondent-
facing regardless of category?" A title can belong to a category using none of the
literal example words (e.g. "LOI (seconds)" and "Hidden: All QC Flags...
Quality Flag N" both match by concept — duration and QC-flag respectively
— without containing the words "time" or "status"). Manually inspect
every hit, whether found by literal term or by category-concept match —
most will be real content (a false-positive "time" match on "How long did
it take to implement X?" is a genuine question), but some will be exactly
this category of missed plumbing. (Observed in practice: a Step 6
block-conflict pre-screen surfaced several variables — `LOI`, `qch`,
`vdropout`, `status`, `vlist`, `qtime`/`qtimeMin`, `vStatus`,
`Q38_Time`/`Q38_Order`, `dTrack` — still classified `outcome` because the
initial Step 4a pass had been scoped to variable-ID patterns and had
missed these title-text signals. They were only caught because the
block-conflict pre-screen flagged implausible "conflicts" between them
and ordinary questions, which was itself a clue that something upstream
had been missed — Step 4a should catch these directly, not rely on a
downstream step's noise to surface them. A second, later project repeated
a near-identical miss: `QCFlagr1`-`QCFlagr6` ("Hidden: All QC Flags...
Quality Flag N") and `LOI` ("LOI (seconds)") were both left `outcome`
because the then-current literal keyword list did not contain "QC",
"flag", "quality", or "LOI" as exact strings — even though this very
SKILL.md already cited `LOI` by name as a worked example above. This is
the reason the category-concept check exists in addition to the literal
sweep: a fixed string list will always eventually miss a synonym or
platform-specific phrasing for a category this document already knows
about. The same project also had `QSamp` ("Hidden Question.
Rep/augment/oversample punch.") left `outcome` — it matches none of the
named categories' literal example words either, but its title explicitly
self-declares "Hidden Question," which is what should have triggered
investigation regardless of category fit. This is the reason the
self-declared-hidden rule exists as a category-independent fallback: even
a six-category list will eventually miss a platform-specific plumbing
variant the categories didn't anticipate, but a title that says "Hidden"
is telling you directly, with no category guesswork required.)

**Every plumbing exclusion made via the category-concept match or the
self-declared-hidden rule (not a literal keyword hit) must cite two
things in its `reasoning`: (1) which category it was matched to (or that
it was caught via the self-declared-hidden rule, naming the declaring
phrase) and why the title's meaning fits, and (2) the real-value
corroboration** — pull the variable's actual values and confirm they
look like metadata (zero/near-zero variance for a flag, a continuous
duration-shaped distribution for timing, a fixed small code set for
status or a sampling-plan punch) rather than a genuine respondent-varying
answer. A category match or hidden-title self-declaration alone, without
the real-value check, is not sufficient grounds to exclude — see the
`Q38_Time`/`Q38_Order` warning below for why.

**Excluding a variable in this step does not forfeit its potential gating
role — the two are checked independently.** `ddt_role = excluded` only
answers "is this real respondent content?"; whether the same variable
also determines downstream eligibility is a separate question tested in
Step 4g, which mandatorily re-screens every `excluded` variable
(plumbing included) as a candidate gate predictor. The schema itself
guards this: `gate_role == 'derived_gate'` requires `ddt_role` in
`{reconstruct, outcome}`, never `excluded`, so `validate_gate_roles()`
will reject any attempt to leave a confirmed gate sitting in `excluded`.
Do not skip Step 4g's excluded-variable gate re-test just because a
variable was confidently excluded here as plumbing.

**A title-keyword hit is a candidate for exclusion, not a verdict — always
cross-check the variable's real values before excluding it.** A platform
can reuse the exact same boilerplate title text for multiple variables
that are *not* actually the same kind of content. (Observed in practice:
a survey platform labeled both `Q38_Time` ("Data node for time data.
Q38_Time.") and `Q38_Order` ("Data node for time data. Q38_Order.") with
near-identical generic "time data" boilerplate. `Q38_Time`'s real values
were small positive decimals consistent with per-item response-time
seconds — genuine timing paradata, correctly excluded. `Q38_Order`'s real
values were a 100%-exact permutation of `1..N` for every respondent who
answered the parent question — the actual top-N RANK each respondent
assigned, i.e. substantive outcome content that a title-keyword match
alone would wrongly exclude as paradata. Before excluding any
title-keyword hit — and especially before trusting a prior review's or
this document's own worked examples of "known plumbing names" — pull the
real values for that variable and confirm they look like metadata
[monotonic IDs, small timing decimals, fixed status codes] rather than a
valid, respondent-varying answer pattern [e.g. a rank permutation, a
free-ranging value set]. Do not copy a variable name into an excluded-list
on pattern-match alone, including from this SKILL.md's own examples —
always re-verify against that specific project's real data.)

**A design/version/rotation/block-ID variable (the "survey-build/version
trackers" category above) requires one additional check before exclusion
that the other plumbing categories do not: confirm it is not the only
recorded link between a response and what the respondent was actually
shown.** Timing paradata, QC flags, and panel-source metadata are safe to
drop because nothing else in the datamap depends on them to be
interpretable. A randomized-design version/block ID can be different: in
choice-based conjoint (DCM), MaxDiff, and similar randomized-stimulus
designs, the version ID sometimes is the *only* record of which
attribute-level content a respondent saw — if nothing else in the
datamap records that content independently, excluding the version ID
permanently severs the only link needed to interpret the response
variables it governs, even though the version ID itself looks like
harmless bookkeeping. Before excluding any such variable:
1. Search the datamap for other variables that already record — per
   task/exposure/option, independently of the version/block ID — the
   attribute-level content the version ID would otherwise be the only
   key to decode (e.g. sibling per-task variables spelling out brand,
   price, feature levels, etc. shown at each exposure).
2. If such variables exist and are themselves retained (not also
   excluded), the version ID is confirmed redundant and safe to exclude
   — cite the specific redundant variables by name in the `reasoning`
   note, not just "confirmed redundant" as an unsupported assertion.
3. If no such variables exist anywhere in the datamap, do NOT exclude
   it. Retain it — typically as `profiling` — and note in its
   `reasoning` that it is required to interpret other retained
   variables and cannot be dropped without an external design file;
   flag this as a dependency/risk for the final deliverable.
(Observed in practice: `hVersion` ("Hidden for version of DCM:", codes
1-8) looked like a routine version tracker and was a safe exclusion —
but only because this project's datamap separately carried the full
per-task attribute content as its own variables (`hBrand_{1-8}r{1-3}`,
`hPAID_{1-8}r{1-3}`, `hROLE_{1-8}r{1-3}`, `hINVESTMENT_{1-8}r{1-3}`,
`hSERVICED_{1-8}r{1-3}`, all retained as `outcome`), so nothing was lost
by dropping the version ID itself. A Sawtooth-style CBC/HB conjoint
export that records only a version/block number plus task choice
responses — with the actual attribute-level design living in a separate
design-matrix file never seen during datamap review — would NOT be safe
to exclude under the same category label; neither would a MaxDiff
item-set version ID with no per-task item variables, or an A/B
creative-version ID with no per-exposure attribute variables. The
category name alone ("version tracker") does not determine safety —
the redundancy check above does.)

**Also scan `answer_label` values for vendor/panel-source names, not just
`question_title` keywords.** Panel-routing metadata is sometimes carried
by a variable whose title and variable_id look unremarkable, but whose
*answer options* are a list of data-vendor/panel-partner brand names
(e.g. known third-party panel providers) rather than anything a
respondent would see or choose themselves. (Observed in practice: a
variable named `xpanelPartner` had an innocuous-looking title and was
missed by the title-keyword sweep entirely; its real answer labels were a
list of panel-vendor company names, confirming it as survey-platform
plumbing only once the actual values were inspected.) Do not clear a
variable as genuine outcome content on title text alone — check its
answer labels too.

**Trap/attention-check items can hide in `variable_label` even within an
otherwise-legitimate battery — scan row-level labels, not just the parent
`question_title`.** The title-keyword sweep above only scans
`question_title`, which is the parent question's wording, not each
individual sub-item's text. An embedded instructed-response/attention-
check item (e.g. a sub-item whose label literally instructs "please
select option X for this item") can sit inside a real, substantive
multi-item battery whose title and variable_id pattern look completely
ordinary, and will not be caught by a title-level sweep or by variable_id
pattern-matching alone — it is indistinguishable from genuine content
until its own label text is read. (Observed in practice, generalized: in
a multi-item frequency/attitude battery, one sub-item's `variable_label`
turned out to contain explicit instructed-response phrasing feeding a
straightliner/QC flag variable, while every sibling sub-item in the same
battery was genuine content. It was missed by the title-keyword sweep and
only caught while separately comparing `variable_label` text across
sibling items during Step 5 loop-vs-battery analysis.) When reviewing any
multi-item battery, read every row's `variable_label` individually (not
just the parent title) and watch for explicit instructed-response
phrasing ("please select", "choose X for this item", "select the Nth
option") — exclude that specific sub-item, not the whole battery.

**Mandatory mechanical completeness check (v3.20) — do not rely on
reading judgment alone to catch every plumbing candidate.** Every other
check in this step (category-concept matching, the self-declared-hidden
rule, the manual sweep instructions above) depends entirely on the
reviewing agent noticing a given title while reading through a
potentially large datamap — there is no code that forces every title to
actually be looked at. Close this gap the same way Step 4f/4h close the
analogous gap for gates and recode/collapse pairs:
1. Call `ddt_review_toolkit.scan_plumbing_candidates(datamap)` once,
   over the full datamap, before closing this step. It mechanically
   regex-sweeps every `question_title` for the named categories above
   plus the self-declared-hidden terms and returns every
   (variable_id, matched_term) hit together with that variable's current
   `ddt_role`/`gate_role`/`reasoning`.
2. Every hit must receive an explicit disposition — one of three valid
   outcomes, not just two: (a) `ddt_role = excluded`, with a `reasoning`
   note prefixed `"Step 4a:"` citing the matched category and the
   real-value corroboration pulled; (b) left at its existing `ddt_role`
   with an explicit `"Step 4a: confirmed not plumbing — ..."` note citing
   the real-value check that ruled it out (as with `Q38_Order` above); or
   (c) `ddt_role = reconstruct` with a populated `reconstruction_rule` —
   a self-declared-hidden title can legitimately be real, substantive
   *derived* content rather than plumbing (e.g. a hidden asset-band
   mirror of a source question), in which case Step 4h's
   reconstruction-rule authoring **is** the disposition; it does not also
   need a separate `"Step 4a:"` note. A hit that is none of these three —
   no "Step 4a" note, not `excluded`, and not a `reconstruct` with a rule
   — is not reviewed, regardless of what `ddt_role` it currently holds.
3. Call `ddt_review_toolkit.find_undispositioned_plumbing_hits(scan_result)`
   after disposing of every hit. It recognizes all three outcomes above
   as resolved and must return empty before Step 4a is considered
   finished — any row it returns is a title-level plumbing signal nobody
   has logged a decision on yet, not an optional follow-up.
(Observed in practice: a title-level plumbing scan on a real project
flagged a variable whose title — "Hidden for terminate:" — matched both
the QC/attrition `"terminat"` pattern and the self-declared-hidden
`"hidden"` pattern, and real values confirmed it was 100% constant across
every respondent, consistent with a terminate flag whose "Yes" branch is
screened out before data delivery. It was still left `ddt_role = outcome`
with no Step 4a reasoning note at all — not because the category rule
didn't exist, but because nothing ever forced the sweep to actually run
and be fully dispositioned.)

**Mandatory survey-spec hidden-variable citation check (v3.20) — Tier 2
evidence is not optional once a spec exists; it must be mechanically
cross-referenced, not consulted only for hard cases.** The "Behavior with
and without a survey spec" table above already establishes that a spec's
self-documenting declarations (`"HIDDEN VARIABLE X BASED ON Y"`, `"Flag
X: If ..."`, `"Set X to ..."`) are the *primary* method for the variables
they name — stronger evidence than a data-only crosstab, because they
state the platform's actual implementation rather than an inferred
pattern. Before v3.20 this was applied inconsistently: nothing forced
every such declaration to be matched against the datamap and cited, so a
reviewing agent could — and did — classify a declared variable from
statistical inference alone while a direct spec quote describing it sat
unread in the same file. (Observed in practice, same project: the spec
explicitly reads `"HIDDEN VARIABLE hS10 BASED ON S10 TO BE USED IN TYPING
TOOL ALGORITHM"` and `"Flag QC1: If QC = 4 OR 5 OR 6 OR 7 OR 10"` — both
direct, unambiguous derivation statements — yet `hS10`'s `reconstruct`
classification and `FlagQC1`'s `excluded` classification were both
reached purely from real-value crosstabs/variance checks, with no
`reasoning` mention of the spec at all. Only the unrelated `hS17r*`
family happened to get a spec citation, because that one needed the spec
to resolve an otherwise-undecidable ambiguity — every other declared
variable's spec evidence was simply never looked up.) Close this gap
whenever a spec file is present (per the Reference section's discovery
command):
1. Load the spec's raw text and call
   `ddt_review_toolkit.extract_spec_hidden_declarations(spec_text)` once.
   It regex-sweeps every line for self-documenting hidden/derived-variable
   declarations and returns the spec-literal variable name, the matched
   pattern, and the full quoted line for citation.
2. Call
   `ddt_review_toolkit.find_undocumented_spec_hidden_vars(datamap, declarations)`.
   It loosely matches each declared name against the datamap's
   `variable_id`s (normalized substring containment, same alias-drift
   tolerance as Step 4e) and returns every plausible match whose current
   `reasoning` does not mention the spec at all.
3. For every row returned, read the quoted spec line in full and update
   that variable's `reasoning` to cite it — the spec quote supersedes a
   data-only inference for that variable's classification where the two
   would otherwise be decided independently. A candidate match from step
   2 is not itself proof of correspondence (the spec's name and the
   fielded `variable_id` can refer to different things coincidentally
   containing the same substring) — confirm the quote actually describes
   that variable's real behavior before citing it, the same triangulation
   standard required everywhere else in this workflow.
4. This check is satisfied once `find_undocumented_spec_hidden_vars`
   returns empty (or you have confirmed no spec file exists, per the
   Reference section). It does not replace the Step 4e presence audit —
   that check is about variables the spec names that are *absent* from
   the datamap entirely; this check is about variables that are *present*
   in both but whose classification never cited the spec's own evidence
   for them.

### 4b. Identify profiling variables

Geography, demographics, firmographics, and derived segment assignments →
`profiling`. Screener/demographics-section variables default to
`profiling` unless they are attitudinal KPIs. Attitudinal batteries that
*feed* a segmentation algorithm are `outcome` (they measure attitudes); the
derived segment assignment itself is `profiling` **only if it does not
also gate other questions**. This is a default, not a final answer — Step
4g's secondary-gating-role check is mandatory for every `profiling`
variable that is itself derived/computed, exactly as it is for
`reconstruct`/`excluded` candidates. If a derived segment assignment turns
out to gate downstream items, the hard constraint in the role model table
applies: it must move to `ddt_role = reconstruct` with
`gate_role = derived_gate` — it cannot stay `profiling` with a gating
role, since `profiling` has no `gate_role` slot to record that fact.

**v3.20 guardrail:** the default above is mandatory, not advisory. Do
not leave a geography/demographic/firmographic/screener variable as
`outcome` on the basis of a blanket rationale such as "this is a
judgment call reserved for the analyst" or "both roles are synthesised
identically" — those statements are true of the engine but are not a
license to skip applying this step's default. For every variable that
matches the geography/demographic/screener pattern, either (a) set
`ddt_role = profiling`, or (b) state the specific attitudinal-KPI reason
that variable is an exception, per variable — not as a single deferred
group. A final `profiling` count of 0 on a project with real screener
questions is a signal the default was not applied and must be
double-checked before moving on, not a conclusion to report as-is.

**v3.20 cross-check (candidate-list completeness):** before finalizing
the profiling-candidate list, re-scan every variable's own `reasoning`
text from Step 3 (typing) for demographic/geographic category language
("nominal demographic category," "geography," "firmographic," etc.).
Every variable whose own Step 3 reasoning already identifies it as such
must be explicitly addressed here — either included in the candidate
list and resolved per the default above, or given a specific exception
reason — never silently absent from both. (Observed in practice: on a
real project, a Hispanic/Latino-origin-subtype question and a gender-
identity question were each typed in Step 3 with reasoning
that named them as nominal demographic categories, yet neither appeared
in the Step 4b candidate list or was reclassified to `profiling` — the
Step 3 finding never carried forward to Step 4b. This is a distinct
failure from the deferral-language gap above: these variables were never
considered at all, not deferred with a rationale. Do not rely on a
single candidate-list pass scoped to obviously-screener-named variables
(e.g. `S1`-`S11`); cross-check against every variable's own Step 3
reasoning regardless of its naming convention, since a real demographic
variable can live outside the screener ID range (the gender-identity
question here was a later-section question, not a screener-numbered one).

**v3.20 geography co-donation grouping.** ATHENA donates per *block*, not
per-variable and not per-row: exactly one donor is drawn per
`(record, block)` and every variable in that block is copied from that
single donor. Geographic variables almost never say so explicitly in
their own documentation, but when two or more end up in separate
singleton blocks (the default for any variable without a shared
`question_group` or regex-family match), each can legally be donated
from a *different* real respondent in the same synthetic row — producing
an internally inconsistent fake respondent (e.g. a DMA from one region
paired with a State from another). Do not wait for stated-derivation
language ("mapping from...", "derived from...") to treat this as a risk;
it is rare and its absence does not mean the risk is absent.

Identify every variable matching a closed geographic-unit taxonomy by
title/label content — country, state/province, region, division, DMA,
MSA, urbanicity, county, zip/postal code, territory, and equivalent
synonyms — regardless of whether it is a directly-asked survey question
or a hidden/system-computed field, and regardless of whether any
derivation text is present. This is a bounded domain-specific category,
not the kind of open-ended "looks structurally similar" judgment Step 7a
reserves for the human analyst, so matching this taxonomy is sufficient
justification on its own. Record the full list of matches; it feeds a
mandatory Step 6 grouping action (see Step 6, item 0b) — do not resolve
the grouping here, only identify the candidates.

**Critical scope limit — group only the respondent's own location, not
geography describing a different entity.** A taxonomy-keyword match alone
is not sufficient; the same keywords also appear in variables that
describe a wholly different real-world fact that should never be forced
into the respondent's-location group — e.g. "which regions does your
company serve," "markets this brand is available in," "countries your
organization operates in." Grouping those with the respondent's own
DMA/State/Region would force an unrelated business/behavioral fact to be
donated atomically with the respondent's home location, which is wrong —
they are independent facts about different entities, not the same
underlying signal. Before adding a taxonomy match to the group, confirm
it describes the respondent's own personal/household location, using
both of these signals together (neither alone is reliable):
  - **Referent phrasing:** self-referential ("you," "your," "entered,"
    "your zipcode," a bare "Hidden Question ... mapping" with no other
    entity named) vs. third-party/entity-referential ("your company,"
    "your organization," "the brand," "markets served," "available in").
  - **Structure:** a singular, one-value-per-respondent field (a
    `profiling`-role demographic/derived-location variable, not part of a
    multi-row `rN`-suffixed battery) vs. a multi-select/grid coverage
    battery (which almost always indicates a different-entity geography
    question, e.g. "select all regions your company serves").
A variable failing either check is not a respondent's-own-location match
and must not be added to the group, even if it matches the keyword
taxonomy — note it as a taxonomy-keyword-but-excluded case in the Step 6
entry's `evidence` so the exclusion is visible, not silently dropped.

**Mandatory mechanical completeness check (v3.20) — the candidate-list
cross-check above was itself only prose until this was added.** The
"re-scan every variable's own Step 3 reasoning" instruction depends
entirely on a reviewing agent remembering to actually perform that scan —
the same gap Step 4a's plumbing sweep closed for exclusion candidates,
now recurring one step later for profiling candidates. Close it the same
way:
1. Call `ddt_review_toolkit.scan_profiling_candidates(datamap)` once,
   over the full datamap. It sweeps `question_title`, `variable_label`,
   **and `reasoning`** (not title alone — the motivating incident below
   was only visible in `reasoning` text) for the geographic/demographic/
   firmographic taxonomy terms above.
2. Every hit must receive an explicit disposition: `ddt_role = profiling`;
   or left at its existing role with a `"Step 4b:"`-prefixed `reasoning`
   note citing the specific attitudinal-KPI exception; or
   `ddt_role = reconstruct` with `gate_role = derived_gate` (the hard
   constraint above, self-evidenced by that assignment — no separate
   `"Step 4b"` note required).
3. Call `ddt_review_toolkit.find_undispositioned_profiling_hits(scan_result)`
   after disposing of every hit. It must return empty before Step 4b is
   considered finished.
(Observed in practice: on the same real project, the same two
demographic questions were each typed in Step 3 with `reasoning` naming
them "nominal demographic category" — exactly the Step 3 cross-check
language above — yet neither
appeared in the Step 4b candidate list, because nothing ever forced that
cross-check to mechanically run against `reasoning` text rather than
relying on an agent happening to re-read it.)

**Birth-year phrasing gap (v3.22).** `DEFAULT_PROFILING_TERMS` originally
relied on a bare `\bage\b` to catch age/demographic questions, which
misses birth-year phrasing entirely (e.g. "In which year were you born?"
— observed in practice on a real project, left at the `outcome` default
with blank `reasoning` because the sweep never flagged it). `\bborn\b` and
`\bbirth\b` were added to close this gap; a bare `\byear\b` was
deliberately rejected as too noisy (it would also match "years of
experience," "model year," "last year," and timer/duration labels). As
with every Step 4b hit, a match still requires an explicit disposition —
this only widens what gets flagged, it does not auto-classify.

### 4c. Confirm remaining as outcome

All substantive survey questions (attitudes, behaviors, preferences,
ratings, frequencies) stay `outcome` unless Step 4f reclassifies them via a
gate check, or Step 6 reveals a Type 4/5 block issue.

### 4d. Escape code detection (`scale_exclude` / `dk_code`)

Same as v1. For every `ordinal`/`rating` variable, inspect each answer
code's label and mark `scale_exclude = TRUE` on rows where the answer code
is an **escape code** — a response that does not belong on the
measurement scale. Never mark a legitimate scale endpoint (e.g. "Never" on
a frequency scale IS a valid scale point, not an escape).

**Escape code patterns** (mark `scale_exclude = TRUE`):
- "Prefer not to say" / "Prefer not to answer" / "Rather not say"
- "Don't know" / "I don't know" / "Not sure" / "Unsure"
- "Not applicable" / "N/A"
- "None of the above" / "None" (when it breaks scale continuity)
- "Other" (when it's a catch-all escape from the scale)
- "Don't track" / "Don't monitor" / "Don't remember"
- "Not asked" / routing sentinels

**Do NOT mark a zero-point scale anchor as an escape.** A label starting
with "None"/"Never"/"Zero" is a keyword false positive trap when it is
actually the quantified low end of an ordered band scale — e.g.
"None - 0%" on a 0% → 100% band scale, "None (0 times)" on a frequency
scale, or "Zero" on a count-band scale. These sit in the same numeric/
positional sequence as the rest of the answer codes (immediately below
"1% to 24%", "1 time", etc.) and are a real, substantive scale point, not
a non-response. Contrast with a genuine "None of the above" sitting
outside an otherwise unordered checklist, which has no such numeric
continuity. Before marking any "None"/"Never"/"Zero"-worded row as an
escape, check whether removing it would leave a gap at the bottom of an
otherwise continuous ordered scale — if so, it is a scale point, not an
escape, regardless of the keyword match.

**Rules:**
- Only mark escape codes on `ordinal` and `rating` variables.
- Do NOT mark codes on `categorical`, `binary`, or `multi_select`
  variables (escape codes only matter for scale calculations).
- If the `scale_exclude` column doesn't exist yet, add it. Leave it
  blank/FALSE for all non-escape rows.
- When in doubt, mark it — the analyst can remove the flag in Pass 3.
- Before finalizing, mandatorily recheck every candidate against (1) the
  scale-continuity test above and (2) the prevalence test below — a
  keyword match alone is never sufficient evidence.

**`dk_code` population:** whenever a row is marked `scale_exclude = TRUE`,
copy that row's `answer_code` into `dk_code` for the same variable
(repeated across all of that variable's rows, same convention as
`ddt_type`/`ddt_role`). `dk_code` is intentionally broader than "don't
know" alone — it captures the full range of escape/non-substantive scale
codes that should be dropped before validation computes means/
correlations on that scale. A variable can have **more than one**
`scale_exclude = TRUE` row (e.g. both "Don't know" and "Prefer not to
say") — copy **every** flagged `answer_code`; `dk_code` may hold multiple
values for one variable. NB6 (v3.04+) collects and matches on all of
them; older NB6 versions only pick up one, so note in the report if a
project's NB6 predates v3.04 and a variable has multiple `dk_code` values.

**Do not rely on memory to get the "repeated across all rows" part
right.** Marking `scale_exclude = TRUE` on just the escape row alone
*looks* complete (the escape code is flagged) while every other row of
the variable silently keeps a blank `dk_code` — a real failure mode that
has occurred in practice and is caught by no other check. Run
`tango.prep.roles_v2.validate_scale_exclude_consistency(dm)` right after
populating `scale_exclude`/`dk_code` for a variable (not only at Step 9)
to confirm every escape `answer_code` is present in `dk_code` on *every*
row of that `variable_id`; it raises `RoleError` naming any offending
variable. This check is also mandatory again at Step 9, alongside
`validate_roles()`/`validate_gate_roles()`.

**This step is mandatory and must never silently produce zero findings.**
Before moving on, confirm you actually performed the Step 3 mandatory
check above — if this step finds nothing because the input datamap had no
`ordinal`/`rating` variables to begin with, that is almost always a sign
Step 3 was skipped, not a sign the survey has no escape codes. A blank
`dk_code` column across the whole datamap is a red flag, not a clean
result — stop and re-verify Step 3 before accepting it. When checking a
candidate escape code, confirm it against the actual survey data (not just
the label text): a real escape code should show up on only a small
minority of respondents relative to the legitimate scale points; a code
used by a large share of respondents is probably a real scale point, not
an escape, regardless of what its label says.

**Mandatory mechanical completeness check (v3.20).** `scan_escape_codes()`
existed in the toolkit with no companion check confirming every match it
finds actually received a disposition — the same unenforced-mandate gap
the other Step 4 sub-steps had before v3.20. Close it:
1. Call `ddt_review_toolkit.scan_escape_codes(datamap)` once, over the
   full datamap.
2. For every `ordinal`/`rating` row it returns, either set
   `scale_exclude = TRUE`, or — for the zero-point-anchor exception above
   — leave it unmarked with a `"Step 4d:"`-prefixed `reasoning` note
   confirming it is a genuine scale point and why.
3. Call `ddt_review_toolkit.find_undispositioned_escape_hits(scan_result)`.
   It is pre-scoped to `ordinal`/`rating` rows (other `ddt_type`s are out
   of scope for `scale_exclude`, not unresolved) and must return empty
   before this step is considered finished.

### 4e. Presence audit (only when a spec is available)

Run the mandatory presence-audit check described in the Reference section
above. Any hidden/computed variable referenced in the spec's routing or
derivation language but missing from the datamap must be reconstructed and
added as a real column — never left silently absent.

**A spec-named helper that isn't present under its exact name is not yet
"missing" — check for an aliased/renamed implementation before concluding
that.** The platform-fielded name for a spec-described helper frequently
differs from the spec's own name for it: a suffix or variant may be
appended (`_Final`, `_thirdparty`, `_raw`, `_v2`), or the fielded data may
implement the same concept under a visibly different name entirely
(e.g. a spec's `looped_competitors` concept fielded as `hQ42`/`hQ42_Final`).
Before recording a spec-named helper as absent:
1. Search the datamap's `variable_id`/`variable_label`/`question_title`
   for substring/stem matches of the spec name, and for common suffix
   variants of it.
2. If a plausible alias candidate is found, **confirm it implements the
   same concept with data, not name similarity alone** — crosstab the
   candidate's value/null pattern against what the spec says the named
   helper should gate or compute, the same triangulation standard already
   required everywhere else in this workflow. A similar name is a
   candidate to test, never proof of equivalence.
3. Only after no exact match and no data-confirmed alias exists should the
   variable be recorded as genuinely missing and reconstructed.
Record which case applied (exact name / confirmed alias — note the
fielded name used / genuinely absent) in `reasoning` so a later reviewer
does not have to re-derive the mapping.

**Scan for every derivation-formula phrasing, not just one.** A spec may
express "this variable is computed from that one" in more than one
wording — e.g. "Set X to Y" for single-value derivations and "Select up
to N from: Z" for prioritized/capped multi-select derivations are
different phrasings for the same underlying concept (a derived variable
with identifiable source variable(s)). A derivation-formula search keyed
to only one exact phrasing will silently miss the others. (Observed in
practice: an initial scan for `Set .+ to` found 8 derived variables but
missed 3 more that used `Select up to \d+ from:` instead — caught only
on a second, broader pass that grepped every bolded lead sentence in the
spec for non-question-like openings, e.g. `Set`, `Select`, `Hidden`.)
Before concluding the presence audit, re-run the search with a
deliberately broad net (every bolded lead sentence that doesn't read like
a real survey question asked of a respondent) rather than stopping after
the first phrasing found.

**Mandatory mechanical completeness check (v3.20), for the structured
declaration patterns.** The "deliberately broad net" re-scan above still
requires manual reading — free-text phrasing variety cannot be fully
enumerated mechanically — but the structured subset of declarations
(`"HIDDEN VARIABLE X BASED ON Y"`, `"Flag X: If ..."`, `"Set X to ..."`)
can and must be completeness-checked the same way Step 4a's Tier-2
citation check is:
1. Call `ddt_review_toolkit.extract_spec_hidden_declarations(spec_text)`
   once (the same call Step 4a's citation check uses — reuse its result
   rather than re-extracting).
2. Call
   `ddt_review_toolkit.find_missing_spec_declared_variables(datamap, declarations)`.
   It returns every declared name with zero plausible datamap matches at
   all (not just uncited ones — that's Step 4a's job).
3. For every row returned, resolve it per the alias-check procedure above
   — confirmed alias (note the fielded name) or genuinely absent
   (reconstruct it) — before this step is considered finished for the
   structured-declaration subset. This does not replace step 2 of this
   section's own broader manual re-scan requirement for phrasings
   `extract_spec_hidden_declarations()` doesn't capture.

### 4f. Gate detection

Work through all three ways a gate can appear, using data + datamap labels
+ spec (whichever are available) together:

- **Explicit routing gates** — read routing language in the spec ("SHOW
  IF...", preambles like "You indicated that..."). Extract the gate
  variable, gate value(s), and controlled variables. `gate_role =
  routing_gate`; `ddt_role` stays whatever it already is (`outcome`/
  `profiling`) — it is still synthesised normally.
  - **Filter every spec-extracted gate/controlled variable against the
    currently loaded datamap before acting on it.** The spec can name
    variables (whole modules, alternate tracks/segments) that are not in
    this dataset at all — e.g. already dropped upstream because this
    project's data covers only one of several tracks the spec describes.
    If a referenced variable is not present in the datamap, skip that
    clause silently: do not register a gate for it, do not report it as
    an "expected null" variable, and do not raise it in
    `flagged_for_review` — it is out of scope for this review, not a
    finding. (This is distinct from the 4e presence audit, which is about
    computed/derived variables that *should* exist as reconstructable
    columns but are missing by omission — an entire unused track/segment
    module is not an omission and needs no reconstruction.)
  - **A spec-confirmed gate does not guarantee every respondent's data
    complies with it.** After confirming a routing gate against the spec,
    still check for small residual rows that violate it (e.g. a
    respondent who answered on both sides of what the spec describes as
    a mutually exclusive split) — these are usually a single-digit-n
    platform or back-navigation artifact, not evidence the gate is wrong,
    but they should be noted rather than silently assumed away once a
    spec citation exists.
  - **Mandatory evidence record and write-back completeness check
    (v3.20) — do not stop at registering a routing gate in the manifest.**
    `derived_gate` assignments above have a mandatory evidence record, a
    required toolkit self-test, and a completion-checklist line that
    together force every confirmed gate to actually land in the datamap's
    `gate_role` column. `routing_gate` assignments had none of this,
    which let a confirmed-with-evidence gate sit in the manifest while the
    datamap's `gate_role` silently stayed `none` — undetected because
    nothing ever diffed the two. Apply the same discipline here:
    1. For every confirmed routing gate, record a `gate_role_note`:
       `Routing gate confirmed: [gate_variable]==[gate_values] <=>
       [controlled_variable(s)] answered, match_rate [X.XXXX]. Spec:
       "[quoted SHOW IF / routing language, or 'data-confirmed, no
       explicit spec clause' if the gate was found via null-pattern
       testing rather than spec text]".` An assignment without this note
       is incomplete.
    2. When a routing gate is one of several structurally identical
       instances (e.g. one gate per loop index in a per-item battery, as
       with a per-brand awareness-gates-rating pattern), confirm and
       record **every instance**, not a representative sample — a gate
       relationship holding for index 1 of a loop is a hypothesis for the
       other indices, not evidence for them; each needs its own match-rate
       confirmation (cheaply vectorized across all indices at once, not a
       reason to only spot-check one).
    3. **Before finalizing, mechanically diff the manifest against the
       datamap**: for every single-variable `routing_gates[].gate_variable`
       (and every `derived_gates` entry's actual gate-bearing source
       variable), confirm the datamap row for that `variable_id` has the
       matching `gate_role`. A manifest entry with no matching datamap
       `gate_role` is an incomplete write-back, not a finding to note and
       move past. Compound/multi-variable gate conditions (a single
       manifest entry whose `gate_variable` names more than one column,
       e.g. a joint condition across two variables) do not map 1:1 to a
       single datamap row by construction — exclude those from the diff
       rather than treating them as failures.
    (Observed in practice: a 28-brand aided-awareness battery
    (per-brand display/awareness flags) was confirmed as a perfect
    1.0000-match-rate routing gate for its paired consideration-rating
    item (per-brand rating columns) for *every one of the 28 brands*,
    correctly registered
    in the manifest with full evidence — but only 1 of the 28 (plus one
    unrelated gate) ever made it into the datamap's `gate_role` column;
    the other 27 silently stayed `none`. The gap was invisible until
    someone manually diffed the manifest against the datamap, because no
    step required that diff.)
- **Derived variable gates** — read derivation rules in the spec (or infer
  from datamap labels when no spec exists), then confirm in the data: does
  the derived variable's value perfectly (or near-perfectly) predict the
  null pattern of a downstream question? If so, `ddt_role = reconstruct`,
  `gate_role = derived_gate`. Remember: a derived gate may have **more than
  one source variable and more than one gated variable** — always list
  every source and every target, even when they span multiple blocks (see
  Type 5a).
  - **Cardinality/count gates are a derived-gate subtype with no data-only
    equivalent — treat them the same way as a cross-block derived gate's
    hard spec dependency.** Some gates are driven by *how many* items a
    respondent selected in a different multi-select battery (e.g. "shown
    only if the respondent selected more than one option in question X"),
    not by a value-match on any single predictor and not by ordinary
    null-pattern correlation between two columns. Neither
    `detect_value_based_gates` nor phi-based co-missing detection
    constructs a "selection count" feature automatically, so this gate
    type is effectively undetectable from data alone unless you
    deliberately build the count feature first. When a spec is available,
    scan explicitly for cardinality language ("select more than one",
    "select at least N", "if more than one choice"); when no spec is
    available, as a fallback compute each multi-select battery's
    per-respondent selection count and test it as a candidate predictor
    like any other. Once found, confirm it against the data exactly like
    any other derived gate before recording it (count > threshold should
    predict the downstream null pattern at or near 100%).
- **Implicit co-missing groups** — find undocumented gates by testing for
  two distinct signatures, both of which are in scope:
  1. **Nullness-vs-nullness** (the classic case): two or more variables
     that are always null together and always answered together
     (null-pattern phi correlation above roughly 0.90) — e.g., a whole
     mini-battery skipped together as a unit.
  2. **Value-vs-nullness** (equally important, and the *more common*
     real-world gate pattern): a variable that is itself **always
     answered — never null** — whose *value* nonetheless perfectly or
     near-perfectly predicts a downstream variable's null pattern. This
     is how most ordinary skip logic actually works (e.g., "if Q14==2,
     ask block X"): the gate variable is fully populated, only the
     gated/downstream variable goes null. **Do not restrict candidate
     gate variables to columns that are themselves sometimes null** —
     that filter would silently exclude this entire, common category of
     gate before it is ever tested. Every variable, null-prone or not,
     is a candidate predictor of every downstream variable's null
     pattern.
  - **Test at the individual-item level, not the block/battery level.**
    Unpack every multi-select/checkbox battery into its component items
    (each row is its own binary variable) and test *each item*, on its
    own, against every downstream variable's null pattern — not only
    spec-named or derived variables, and not the battery as a whole. A
    single item within an otherwise ordinary battery can be a perfect,
    undetected gate on a later question even when the battery *as a
    whole* shows no such relationship: one specific checked reason can
    predict a later question going blank, while the other nine items in
    the same battery predict nothing. Testing at the battery/group level
    dilutes or hides exactly this signal, because it gets averaged in
    with unrelated sibling items. This is a known miss mode: a checkbox
    item was found post-hoc to be a perfect gate (selecting it → 0%
    answered a later question; not selecting it → 100% answered it) that
    the review had not flagged, because (a) the gate search had been
    scoped to named/derived candidates rather than every raw item, and
    (b) the checkbox item itself is never null, so a nullness-only
    candidate filter excluded it from consideration even if it had been
    tested individually.
  - **Minimum sample-size guard.** A high phi value computed from a small
    group is not trustworthy. Phi is derived from a chi-square statistic
    (phi = sqrt(chi-square / n)), and that approximation breaks down when
    cell counts are small — a handful of respondents can produce a
    "perfect" phi of 1.0 purely by chance co-occurrence, not a real gate.
    Only treat phi >= 0.90 as gate evidence when **both** compared groups
    (e.g., item selected vs. not selected) have **n >= 10**. Below that
    threshold, do not assert a gate, and do not silently drop the pattern
    either — register it with a note such as "phi = X on n = Y — below
    minimum sample size to confirm as a gate, needs manual check" and set
    `flagged_for_review = TRUE`.
  - **Base-rate degeneracy guard.** A separate failure mode from the
    sample-size guard above: a dependent variable whose own marginal
    null rate (or non-null rate) is already extreme — e.g. answered by
    98%+ or 2%-or-fewer of all respondents regardless of anything else —
    will show a spuriously high "match rate" against *almost any*
    predictor, including ones with no real relationship to it at all,
    simply because the base rate alone nearly satisfies the match
    threshold. (Observed in practice: a panel-partner code with no
    missingness of its own "matched" a near-always-answered battery item
    at 100% purely because both happened to be populated for nearly
    everyone — not because the panel code gates that item.) Before
    accepting a high match rate as gate evidence, check whether the
    dependent's own unconditional (marginal) rate already comes close to
    the observed conditional rate — if a trivial "always predict the
    majority class" rule would score nearly as well as the candidate
    predictor, the predictor is not adding real information and the
    match is not gate evidence, regardless of its raw percentage. Require
    the predictor to produce a meaningfully different rate between its
    own value groups (not just a high rate in an absolute sense) before
    recording a gate.
  - **Hub-fanout check (derived-variable lineage vs. independent gates).**
    After filtering candidates with both guards above, collapse remaining
    (predictor, dependent) pairs to the question_id level and count how
    many distinct dependents each predictor explains. A predictor with an
    abnormally large fanout (dozens of distinct dependent questions) is
    rarely dozens of independent gating relationships — it is far more
    often a single **derived-variable lineage chain**, where a source
    question is copied/recoded into one or more downstream "roster" or
    "flag" variables (e.g. a per-item multi-select battery recoded into a
    prioritized/merged roster variable, then recoded again into a hidden
    pipe-text helper variable), each near-tautologically reproducing the
    same per-item presence pattern as its source. (Observed in practice:
    a multi-select vendor-evaluation question was explicitly recoded by
    the spec into a "selected choices with write-ins" roster variable,
    which was itself merged into a prioritized roster variable, which fed
    a hidden pipe-text helper — four layers, >90% item-level agreement
    at every link, collectively surfacing as one predictor "gating" 80+
    unrelated-looking dependents in the raw scan.) Before cataloging each
    pair in a high-fanout hub as a separate gate, check whether the
    predictor and its dependents share the same per-item roster
    structure (matching item indices/labels, e.g. r1=Vendor A, r2=Vendor
    B across multiple variables) and near-1:1 item-level agreement. If
    so, record it once as a derivation/lineage note (source question ->
    each derived variable, in order) plus a single loop-gate pattern
    describing what the *shared roster* gates downstream — not as one
    gate entry per pair.
  - **Rule out non-response before hunting for a predicate.** When a
    block's null pattern does not match any candidate predictor at your
    confirmation threshold, do **not** jump straight to testing more
    candidate variables — first check whether the "not asked" rows are
    actually non-response/attrition rather than a logic-driven skip.
    (Observed in practice: a residual was investigated purely as a
    predicate-matching problem — testing predictor after predictor —
    without first checking this, even though every column needed for the
    check was already loaded.) Before investigating further predicates,
    confirm all three of:
    1. **Completion status** — do the "not asked" respondents have the
       same completion/status code as the rest of the sample (e.g. full
       complete), or are they disproportionately terminates/partials? If
       the latter, this is attrition, not a gate — stop investigating
       predicates and document it as a completion artifact instead.
    2. **Whole-block vs. scattered nulls** — within the affected
       battery/group, are *all* sub-items null together for each "not
       asked" respondent (whole-block skip), or is nullness scattered
       unevenly across sub-items per respondent (ordinary item-level
       non-response, not a block gate)?
    3. **Continuation past the block** — do the "not asked" respondents
       have non-null answers on questions *later* in the survey? If yes,
       they kept answering after the skip, which rules out early
       termination/dropout as the explanation.
    Only after all three confirm a genuine logic-driven block skip should
    you continue testing candidate predicates for it. If a predicate
    still cannot be found, register the residual with
    `flagged_for_review = TRUE` and a note that states explicitly that
    non-response was checked and ruled out (cite the status/whole-block/
    continuation evidence), so a later reviewer does not have to re-derive
    that it isn't simply missing data.
  - Trace each confirmed cluster to its upstream gate variable, explicit
    or derived. If no variable can be identified even after tracing,
    register the group in `sequence_groups` with a note and
    `flagged_for_review = TRUE` rather than asserting a gate that cannot
    be named.
  - **This tracing is recursive — a confirmed `derived_gate` is a new
    dependent to trace, not a stopping point.** Once variable A is
    confirmed to gate downstream targets B, C, D..., A's *own* null/
    non-null pattern still needs an upstream predictor unless A is
    answered unconditionally by 100% of respondents. Do not treat "A
    exactly gates B/C/D" as the end of the chain just because A itself
    has a clean, well-evidenced reconstruction rule — a derived variable
    being a perfect gate for its downstream siblings says nothing about
    what determines *A's own* presence. Re-run the same candidate search
    (vectorized co-missing/value-gate scan, or a targeted check against
    earlier vendor/option-selection batteries when A is one slot of a
    parallel loop — see Step 5) with A itself as the dependent variable
    before accepting the chain as complete. Only after that search is
    actually run and fails to surface a confident predictor should you
    record `mechanism_confidence = gate_confirmed_mechanism_unconfirmed`
    and set `flagged_for_review = TRUE` on A — citing the search that was
    run and its result, not merely that the spec doesn't name a
    mechanism. (Observed in practice: a family of loop-slot gate flags
    for a vendor/competitor comparison battery was correctly confirmed to
    gate its comparison-battery targets, and was flagged with
    `mechanism_confidence = gate_confirmed_mechanism_unconfirmed` — but
    the note only explained that the spec doesn't document the
    competitor-selection algorithm; no search was actually run against
    candidate upstream variables (e.g. an earlier vendor-awareness/
    evaluation battery that plausibly determines which slots fire per
    respondent). Because that upstream link was never searched for, it
    also never appeared in `routing_gates`, so synthesis had no
    conditioning signal for the gate flags' true, much sparser null rate
    and reproduced a flat, unconditional approximation instead — a
    guardrail/fidelity failure traced back to an incomplete gate chain,
    not a wrong gate.)
  - **Vectorized pre-screen (run this first — do not defer it).**
    `tango.corr.missingness_gates` (`detect_missingness_gates`) covers the
    nullness-vs-nullness signature across all column pairs in one
    vectorized pass. `tango.corr.value_gates` (`detect_value_based_gates`,
    `summarise_value_gates`) covers the value-vs-nullness signature the
    same way, testing every (predictor, value, dependent) triple at once
    instead of column-by-column. Run these at the *start* of this step on
    large datamaps (per the Step 0 planning note) to triage candidates
    fast — roughly a 3x speedup over testing every pair by hand — then
    manually confirm each surfaced candidate against the mandatory checks
    above (sample-size guard, item-level unpacking, upstream tracing)
    before recording it. These functions narrow the search space; they do
    not replace the individual-item-level verification required above.
  - **On a full-datamap scan, use `detect_and_triage_value_gates` (or
    `triage_candidate_gates`/`classify_hub_predictors` directly) instead of
    re-deriving the guard pipeline by hand.** `detect_value_based_gates`
    run across an *entire* datamap (not a pre-scoped subset) routinely
    produces tens or hundreds of thousands of candidate rows, almost all
    noise. `tango.corr.value_gates.detect_and_triage_value_gates` runs
    `detect_value_based_gates` and feeds its output straight into
    `triage_candidate_gates` in one call, so the raw, untriaged table is
    never the first thing produced or inspected — call
    `detect_value_based_gates` directly only when you specifically need
    the untriaged rows (e.g. to inspect why a candidate was dropped).
    `triage_candidate_gates` (called internally, or directly if you
    already have a raw `detect_value_based_gates` result in hand) applies
    the three-stage guard pipeline (sample-size, base-rate
    degeneracy, and a known-gate-aware hub-fanout split that separates
    already-registered gate predictors with legitimately high fanout from
    genuinely *unregistered* hubs that still need a look — it does not
    blindly exclude every high-fanout predictor, which would risk hiding a
    real gate behind an "artifact" assumption). Feed its
    `"unregistered_hub"` output into `classify_hub_predictors`, which
    performs the cross-question-stem-vs-already-explained check: a hub
    predictor is flagged `likely_confound=True` only when every one of its
    matched dependents is both cross-question (not a trivial sibling
    sub-item of the same battery) and already independently explained
    (has a `gate_role`, a `reconstruction_rule`, or `ddt_role == excluded`
    in the datamap). Predictors not meeting that bar — including ones
    whose remaining issue is same-question siblings, which still needs a
    quick look even though it's rarely a real gate — are returned for
    manual review rather than silently dropped. Always do a final manual
    check of each dependent/predictor still flagged for review; the
    helper narrows the field, it does not replace judgment. (Observed in
    practice: this exact pipeline, first hand-rolled ad hoc on a real
    project's ~300k-row full-datamap scan, surfaced one real new gate
    directly — plus, once formalized into these two reusable functions and
    re-run, several more real gates the ad hoc pass had missed, including
    one case where the *wrong* predictor had been assumed correct at a
    much lower match rate instead of being pushed to find the true
    100%-match predictor. A hand-rolled pipeline that stops re-deriving
    guard logic from scratch each time, and is actually re-run after new
    gates are
    registered rather than treated as a one-shot pass, catches materially
    more than either a manual review or a single unverified pass alone.)
  - **Mandatory verification method for every `classify_hub_predictors`
    "still needs review" disposition — do not dismiss by structure/role
    alone.** A candidate returned for manual review must be resolved by
    (a) computing the actual null-rate crosstab between the predictor's
    value and the dependent's null rate (the same "data-confirmed 100%"
    test already required for every registered gate), and (b) directly
    citing the dependent's own ASK IF/SHOW IF spec clause (or confirming
    none exists). Reasoning from `ddt_role` or structural similarity alone
    (e.g. "it's an ordinary outcome item, not a hidden/derived variable")
    is **not** an acceptable disposition and must not be used to close out
    a candidate — an ordinary asked-question predictor can still gate
    another ordinary asked-question dependent (see `ADOPTION2`→`BUD8`,
    `MS11`→`MS11A`/`MS11B` for confirmed examples of exactly this
    pattern). If the crosstab shows a near-deterministic split (e.g. >=90%
    gap between the two null rates), treat it as a gate signature requiring
    the spec check, regardless of how many other predictors are being
    batch-reviewed at the same time. **Do not substitute a "spot-check the
    top N by n_dependents, generalize the rest" shortcut for this per-item
    check** — every row in the `classify_hub_predictors` manual-review
    output must individually clear both tests before being logged as
    Type 4a/confound; a predictor cleared without both pieces of evidence
    recorded is treated as unresolved. This is a hard gate — do not
    conclude Step 4f until every manual-review candidate has both a
    null-rate crosstab result and a spec citation (or confirmed absence)
    recorded. (Motivating case: `MS2r{1..14}` has an explicit per-row
    `SHOW IF (4,5,6) IS SELECTED FOR N IN MS1` clause and a 100%
    deterministic null-rate split against `MS1`, but was dismissed in a
    prior run as "ordinary outcome item, not a hidden/derived routing
    variable" without checking either — a missed gate that produced an
    incomplete routing manifest, caught only after external review of
    synthesized output.)
  - **NaN (not asked) vs. 0 (asked, not selected) on 0/1-coded multi-select
    items — do not conflate these.** Multi-select battery sub-items in
    this codebase's convention are coded `1` = selected, `0` = offered but
    not selected, and `NaN` = the respondent was never shown this item at
    all. A column can therefore be non-null for 100% of respondents (every
    value is `0` or `1`, never `NaN`) even though it is a real, selectable
    survey item — this does **not** mean the item was asked to everyone
    unconditionally, and it does not mean the column is gate-free. When
    checking whether a predictor gates a dependent, the informative signal
    is almost always the predictor's **value** (specifically `== 1`,
    selected), not its nullness — a predictor that is never null can still
    be a perfect gate for a downstream question. Conversely, when checking
    whether an entire battery/question was asked at all vs. skipped, test
    for **all-NaN across every sub-item of that question** (not any single
    sub-item's nullness, and not another variable's nullness as a proxy).
    (Observed in practice: a manual crosstab nearly missed a real, clean
    gate — one specific multi-select option (selected by ~30% of a
    population) perfectly predicted whether a downstream free-text
    follow-up question was asked at all (100% asked when selected, 0% when
    any other option or combination was chosen) — because the first check
    used `.notna()` on the predictor column instead of `== 1`; since the
    predictor had zero missingness of its own, every row passed the
    (wrong) notna filter and the comparison degenerated to "rate across
    everyone" instead of "rate conditional on this option being selected."
    `detect_value_based_gates` itself is not affected by this specific
    mistake since it iterates every unique value separately including `0`
    and `1`, but it can still miss these columns entirely for an unrelated
    reason — see the `multi_select` predictor-eligibility note below.)

### 4g. Secondary-gating-role check

Run the mandatory check from the Reference section: before finalizing any
variable as `reconstruct`, `excluded`, **or `profiling` when it is itself
derived/computed** (see Step 4b), confirm it does not also have a
downstream gating role — i.e. that *its own* value is what a downstream
question's null pattern is keyed on, not merely that it feeds into the
computation of some other gate. If it does have such a role, its
`gate_role` must be `derived_gate` — which for a `profiling` variable
means moving it to `ddt_role = reconstruct` per the role model's hard
constraint, not leaving it `profiling` with an implied-but-unrecorded
gate. Being named as a *source* in another variable's derived-gate entry
is not sufficient on its own — see the Reference section check.

**Positive verification test for gate_role on reconstruct variables.**
For every `reconstruct` variable that appears as a `source_variable` in
any `derived_gates` manifest entry, apply this two-part test before
assigning `gate_role`:

1. **Null-pattern test (the gate test).** Does this variable's *own*
   null/non-null pattern determine whether downstream questions are shown?
   Specifically: are there respondents for whom this variable is null AND
   those respondents are systematically skipped past a downstream block?
   If yes → `gate_role = derived_gate`. The variable itself is a gate.

2. **Value-input test (the source test).** Is this variable non-null for
   every respondent on its routing path — i.e. does it take a value (0 or
   1, or a vendor code, or any scalar) for every respondent who was shown
   its parent question — and is its *value* (not its presence/absence)
   what feeds into a gate computation? If yes → `gate_role = none`. The
   variable is a source input to a gate, not a gate itself.

The two cases are mutually exclusive. A variable that is non-null for all
respondents on its routing path cannot simultaneously be a routing gate —
a gate manifests as a null pattern, not a value. Common examples of the
source-not-gate case: an outcome-mirror variable (e.g. a per-vendor
awareness flag that mirrors a universal awareness question, non-null for
all respondents) may feed a derived gate's computation ("show Q22 only for
vendors the respondent is aware of") but is itself non-null for all
respondents on that path. Setting `gate_role = derived_gate` on such a
variable causes ATHENA to null it out for "off-path" respondents — but
since it has no null pattern of its own, ATHENA infers "off-path" from
the downstream gated variables being null, which are null for a different
reason (a routing gate further upstream). The result is a variable that
should be universally populated being incorrectly set to null for a large
fraction of synthetic records.

**In brief:** ask "does this variable's own nullness gate anything?"
not "does this variable appear in a derived_gates entry?" Only the
former warrants `gate_role = derived_gate`.

**Mandatory evidence record for gate_role assignments.** For every
`reconstruct` variable whose `gate_role` you set — whether to
`derived_gate` or `none` — record the result of the two-part test in
the datamap `gate_role_note` field (or equivalent annotation column)
using this format:

```
Null-pattern test: [variable IS / IS NOT] null for some respondents on
its routing path. Gate test result: [GATE / NOT A GATE].
Value-input test: [variable IS / IS NOT] non-null for all respondents
on its routing path. Source-not-gate result: [SOURCE / NOT SOURCE].
Assignment: gate_role = [derived_gate / none]. Reason: [one sentence].
```

An assignment without this record is treated as incomplete and must
be redone before the datamap is finalised. The most common failure —
assigning `derived_gate` to an outcome-mirror variable because it appears
as a source in a derived_gates entry — produces no error at
classification time but causes ATHENA to null out
universally-administered variables in synthetic output. This failure is
only detectable via TANGO missingness tests, making the evidence record
the only reliable prevention mechanism.

**Use the toolkit to run this test and render the record.** Call
`tango.corr.gate_role_scan.evaluate_gate_role()` (re-exported as
`run_gate_role_check()` in `ddt_review_toolkit.py`) with the variable,
its routing-path mask, and the survey data — it runs both parts of the
test directly against the data and returns a structured result,
including an `ambiguous_needs_manual_review` flag when the "mutually
exclusive" assumption above doesn't hold cleanly. Pass the result to
`render_gate_role_evidence()` to produce the exact `gate_role_note` text
in the format above, and log it to a per-project `EvidenceLedger`
(`tango.corr.evidence_log`) instead of retyping it by hand. Do not hand-
author this note when the toolkit can produce it from a real test run —
only fall back to manual wording for the `ambiguous_needs_manual_review`
case, and say so explicitly in the note.

**Mandatory mechanical completeness check (v3.20) — generate the required-
variable list, don't hand-type it.** `run_gate_role_check()` records
evidence per variable when called, but nothing previously forced the
*set* of variables requiring a call to be enumerated completely — an
analyst hand-assembling `ledger_required_keys={"gate_role": [...]}`
could, like every other manual-enumeration gap this version fixes,
silently omit one. Call
`ddt_review_toolkit.find_variables_needing_gate_role_check(datamap, manifest)`
once the `derived_gates` manifest entries exist, and pass its return value
directly as `ledger_required_keys["gate_role"]` in the
`run_completion_audit()` call at Step 9/13 — it derives every
`reconstruct` variable appearing as a `source_variable` in any
`derived_gates` entry directly from the manifest and datamap, rather than
depending on a manually-typed list staying in sync with them.

(Observed in practice: a family of per-variable mirror flags — each
mirroring a universal question and non-null for all seed respondents —
was assigned `gate_role = derived_gate` because the flags appeared as
source variables in a derived_gates entry. ATHENA inferred their
"off-path" rows from the null pattern of the downstream gated variables,
which were themselves gated by a further-upstream routing gate. Result:
the flags were 0% non-null in synthetic output despite being 100% non-null
in real data — a complete reconstruction failure for a universally-
administered variable. Correct assignment was `gate_role = none`.)

**A second, distinct failure mode: overwriting an already-correct
`gate_role` without re-running the test.** A variable can legitimately
pass the two-part test once (e.g. `gate_role = none`, confirmed via
`run_gate_role_check`), and then — later in the same review, while
registering an unrelated nested/downstream gate finding that happens to
involve this variable's value as a predicate — get its `gate_role`
reassigned to `routing_gate`/`derived_gate` by a second, unconditional
`set_gate_role()` call that does not re-run the test. This silently
discards a correct, evidence-backed determination. Rule: once a
`gate_role` has a recorded evidence note, any later code path that
touches that variable's gating status must either (a) re-run the
two-part test before calling `set_gate_role()` again, or (b) if the new
finding does not change the variable's own null-pattern/value-input
classification, use `append_reason()` to document the new finding
without calling `set_gate_role()` at all. Before finalizing, grep the
whole review script/notebook for every `set_gate_role()` call on a given
variable and confirm there is at most one terminal, test-backed call per
variable — not one correct call followed by a later unconditional
overwrite.

**This check applies to every `excluded` variable too, not only
`reconstruct` candidates — including survey-platform plumbing.** Marking
a variable `excluded` (plumbing, QC, timing, panel metadata) answers "is
this real respondent content?", not "could this still determine
downstream eligibility?" Those are separate questions. Explicitly test
every `excluded` variable as a candidate predictor against every real
(`outcome`/`profiling`/`reconstruct`) dependent, the same way Step 4f
tests any other candidate gate — do not assume plumbing can't gate
content just because it isn't content itself. In practice this means
temporarily treating `excluded` columns as eligible predictors for one
pass of `detect_value_based_gates` (its datamap-based predictor filter
normally restricts to categorical-like `ddt_type`s and will silently skip
`excluded` variables otherwise). When reviewing the results, apply the
hub-fanout guard particularly carefully here: a QC/speeder flag, a
presentation-order paradata array, or a hidden pipe-text helper will
often show a *high match rate across dozens or hundreds of unrelated
questions at once* (a global cohort/artifact effect) — that scattered,
broad-fanout signature is the opposite of a real gate, which should
narrowly predict a small, specific, substantively related set of
downstream questions. (Observed in practice: an audit of all ~500
`excluded` variables in one project surfaced two such scattered-fanout
clusters — a panel-partner code and several "Hidden in live"/paradata
helper arrays — each correlating with 60-235 unrelated dependents; both
were already correctly excluded, and neither was a real gate. No
`excluded` variable in that project needed reclassification, but the
check must still be run and the result stated, not assumed.)

**Before accepting a "necessary but not sufficient" predictor as the end
of the line, search for a hidden raw/"Final" variable pair.** Some survey
platforms implement loop/vendor eligibility in two data-visible stages: a
raw candidate-list variable (initial eligibility/randomization pool) and
a second "Final" variable (the actual post-quota/post-randomization
selection), with the Final variable always a strict subset of the raw
one. The Final variable is the true gate and is frequently sitting in the
data already misclassified as `excluded`/`gate_role: none` plumbing
because its name doesn't look like respondent content. Before concluding
a candidate predictor is "necessary but not sufficient" and moving on,
grep every hidden/derived variable name in the datamap for a
"Final"/similarly-suffixed sibling of the candidate and test it directly
— if found, confirm it as the gate with a full crosstab (expect ~100%
exact match). Do not, however, assume a parallel Final-stage variable
exists for every structurally similar loop in the same project without
actually checking each one independently — confirm its absence by
exhaustive search (every plausible derivation path tested) just as
rigorously as you would confirm its presence, and document a genuinely
unrecoverable mechanism as such with the specific tests performed, not as
an assumption. (Observed in practice: a vendor-comparison loop's
per-slot eligibility was "necessary but not sufficient" when tested
against the raw candidate-list variable alone (various partial-match
rates) but reached a 100% exact match across every slot once reframed to
test the corresponding hidden `*_Finalr{slot}` variable, which had been
sitting in the data as `ddt_role: excluded`/`gate_role: none`. A second,
structurally similar loop in the same project was searched the same way
— no "Final"-suffixed sibling existed anywhere in its hidden-variable
family — and after testing every other plausible derivation path (raw
nomination flags, per-respondent code-aligned lookups) without a clean
match, that second loop's residual eligibility logic was documented as
genuinely unrecoverable from the available data, not as an open item.)

**Stop re-verifying a hypothesis once the evidence is already
sufficient — and check your data's actual shape before writing the next
script.** Two related failure modes to watch for while triaging a large
candidate list (e.g., the full-datamap vectorized gate scan):

1. *Redundant re-verification.* If one method (say, a cross-question
   stem analysis) already shows a clean, consistent pattern across the
   full remaining candidate set (e.g., "100% cross-question fan-out,
   every dependent already explained by a known gate"), don't immediately
   run a second and then a third independent method chasing the same
   conclusion "just to be sure" with no new question being asked. Decide
   up front what would make the hypothesis sufficiently confirmed (a
   concrete threshold or pattern), stop and document the finding as soon
   as that bar is met, and only add another check if it targets a
   specific remaining doubt the prior method didn't address — not as a
   generic re-run of the same idea. **This permission to stop is not a
   license to stop quietly.** Before relying on it, write down — in the
   same note where the finding is recorded — the specific threshold or
   pattern you decided would count as sufficient confirmation *and* the
   actual result that met it (e.g. "threshold: ≥95% fan-out across the
   full candidate set with zero exceptions; result: 100% fan-out, 0
   exceptions, n=36"). A decision to stop early that cannot point to a
   stated threshold and a stated result against it was not actually
   governed by this rule — go back and state both, or run the additional
   check.
2. *Unverified assumptions about data shape in ad hoc scripts.* Before
   writing a new throwaway script that filters/joins on a column's
   values (e.g., `df['dependent'] == 'Q22'`), check what that column
   actually contains in the file you're about to query (`.unique()`,
   `.head()`) rather than assuming it matches the naming convention used
   by a *different* script's internal logic (e.g., a stem-extraction
   step that only exists in the display/summary layer, not the raw
   data). A query that silently returns zero rows because of a naming
   mismatch is not negative evidence — treat an empty result as a bug to
   investigate, not a conclusion.

(Observed in practice: after already establishing via two independent
methods — a cross-question stem analysis and a match-rate distribution
check — that ~36 remaining hub predictors were confounds rather than new
gates, a third ad hoc script was written to re-confirm specific example
pairs by querying the raw scan CSV for exact dependent-column values like
`'Q22'`. It returned empty results for every pair, not because the
hypothesis was wrong but because the raw CSV stores full sub-item column
names like `Q22r1`/`Q22r2`, while only the display-layer summary had
collapsed them to the `Q22` stem — an assumption carried over from a
sibling script without being checked against the actual file. The fix is
procedural: once two methods agree, commit to the conclusion and
document it; if a third check still seems warranted, inspect the real
column values first.)

### 4h. Reconstruction rules

For every variable with `ddt_role == reconstruct`, write an explicit rule
in the `reconstruction_rule` column using this exact tagged format —
ATHENA's rule extractor looks for the literal `Python:` tag and will
silently fail (leaving the variable 100% null in synthetic output) if it
is missing, even when the surrounding text is logically equivalent:

```
Plain English: <human-readable description>. Python: <evaluable expression>. Sources: <source column name(s)>.
```

**Verify this mechanically, do not eyeball it.** Call
`T.validate_reconstruction_rule_format(text, variable_id)` on every
reconstruct-role rule as you write it (it also runs automatically inside
`validate_and_finalize_datamap()` at Step 9, but do not rely on discovering
a violation that late — fix it at authoring time). It confirms the tagged
structure is present *and* that the extracted `Python:` text actually
`compile()`s as Python, catching the specific failure mode where a fluent,
complete-sounding English description follows the `Python:` tag instead of
an evaluable expression (e.g. "Python: X = lookup(Y) where Y in {...} ->
1 (label), ... i.e. X equals the value recorded for ..." reads as a
correct explanation to a human but is not valid Python and ATHENA will
fail/null the variable on it).

The Python expression is evaluated with `row` bound to the current
synthetic record (a pandas Series), e.g.
`Python: 1 if row.get('Q14') == 2 else 0`. Do not substitute a
differently-worded or untagged rule (e.g. "`SOURCE_VAR = 1 iff
Q20rN == 4`") for this format — only the literal `Plain English: ... .
Python: ... . Sources: ... .` structure is parsed; anything else is
treated as unrecoverable and the variable is written as null. This
applies to every variable with `ddt_role == reconstruct` whose rule is
programmatically expressible.

For rules that are genuinely not recoverable (slot assignment algorithms,
tie-break logic, least-fill helpers), do not force a `Python:` expression —
instead write a plain-English rule that includes the phrase
"exact algorithm not fully recoverable". ATHENA recognises this phrasing
and correctly leaves those variables null rather than evaluating a guessed
expression.

**Before accepting that fallback, check whether the variable should even
be `reconstruct` at all.** The "exact algorithm not fully recoverable"
path only makes sense for a genuine cross-block derived gate (Type 5a),
where donation cannot substitute for the missing formula. For a
within-block derived variable — most commonly a loop slot identity
variable (Step 5) — an unrecoverable formula means it must instead be
reclassified `ddt_role = outcome`, so it is populated by direct donation
rather than left permanently null. Do not default to the
unrecoverable-reconstruct path merely because the slot/tie-break logic
resists an inline expression; first ask whether the variable's own
donation block would carry a correct value anyway. See the "Role model"
section above for the full rule.

**The `data-only-inferred` confidence tier does NOT permit omitting the
`Python:` tag.** A rule classified as `data-only-inferred` means its
mechanism was inferred from data rather than confirmed by the spec — but
if the mechanism IS expressible as an inline Python expression (even
approximately), it MUST still have a `Python:` tag. The confidence tier
describes how certain you are that the rule is correct; it does not
describe whether the rule is expressible. Only use plain English without
a `Python:` tag when the algorithm genuinely cannot be expressed inline
(custom function logic, multi-row tie-break procedures, etc.) and include
"exact algorithm not fully recoverable" in that case.

In other words: if you can write it as Python, write it as Python
regardless of confidence tier. If you cannot, mark it unrecoverable
regardless of confidence tier. The two decisions are independent.

**Record a confidence tier for every reconstruction rule, not a binary
spec-present/absent flag.** A rule's trustworthiness spans a real
spectrum, not two states: **data-confirmed** (spec and data agree, or the
mechanism was independently tested against real respondent data and
matches) is highest; **spec-stated-unverified** (the spec gives an
explicit rule but its text is incomplete, truncated, or garbled, or it
has not yet been tested against data) is middle; **data-only-inferred**
(no spec available, mechanism inferred from correlation/label text alone)
is lowest. Note the tier directly in `reasoning` or
`flagged_review_note` next to the rule.

All three tiers still require a `Python:` expression if the rule is
programmatically expressible. The tier describes your confidence in the
rule's correctness — it does not describe whether the rule can be
written as Python. A `spec-stated-unverified` rule with an obvious
Python expression must still have the `Python:` tag; an uncertain
expression is better than a silent null. Only omit the `Python:` tag
when the algorithm genuinely cannot be expressed inline, and always
include "exact algorithm not fully recoverable" in that case — this is the same "semantic claim
becomes a testable, confidence-scored claim once checked against data"
standard applied earlier in this document, made explicit per-rule instead
of left implicit. When this variable's gate also becomes a
`derived_gates` entry in the Step 10 manifest, carry the same tier
forward into that entry's `mechanism_confidence` field (see below) — the
datamap note and the manifest field should never disagree about how
confident this rule is.

**Confirming that a gate exists is not the same as confirming the
derivation algorithm — do not conflate the two.** Verifying a derived
variable's *presence/null pattern* against the data (e.g. "slot N is
filled iff the Nth loop instance was asked") only confirms gating. It
says nothing about the separate claim of *which value* the variable
takes or *how* that value is computed (e.g. "slot N holds whichever
vendor was selected 1st/2nd/3rd" vs. "by priority" vs. some other
ordering rule). Before writing a `reconstruction_rule` that describes a
specific value-derivation mechanism, that mechanism itself must be either
(a) an exact formula quoted or closely paraphrased from the spec, or (b)
independently verified by actually testing the claimed mechanism against
real respondent data (e.g. checking that slot N's value literally equals
the Nth selected code in the source variable's raw response order, not
just that the two are null/non-null together). If neither is true, do
not assert the mechanism as fact. Write the rule as what is actually
known (e.g. "gated by presence of loop instance N in SOURCE_VAR; exact
value-selection order not verified against data or spec") and set
`flagged_for_review = TRUE` with a note naming exactly what is
unconfirmed — this is precisely the case the Step 10 manifest's
`mechanism_confidence = gate_confirmed_mechanism_unconfirmed` value
exists for: the gate/presence relationship is solid, only the specific
value-selection mechanism is not. (Observed in practice: a
reconstruction_rule asserted
"derived as the Nth selected vendor" for several loop slot-identity
variables, worded as settled fact, when only the gating/presence
relationship had actually been tested — the ordering mechanism itself
was inferred from label text, not confirmed. Similarly, a
reconstruction_rule for a "final prioritized selection" variable was
written from the variable's label alone, with no spec formula and no
data test, and should have been flagged as unconfirmed instead of
stated outright.) This guard applies narrowly to the *mechanism claim*
inside `reconstruction_rule` text — it does not relax the sample-size,
base-rate, or hub-fanout guards above, which govern whether a gate
relationship itself may be asserted at all.

**Hard rule: no function calls in reconstruction rule expressions.**
The expression after `Python:` is evaluated by ATHENA using Python's
`eval()` with a namespace containing only `df` (the current synthetic
row as a dict-like accessor), `row` (the row as a pandas Series), `pd`,
`np`, and standard Python builtins. It must be a self-contained inline
expression. It must not call any named function that is not a Python
builtin or a `pd`/`np` method — specifically, it must not call any
custom or project-specific function by name, even if such a function
would correctly describe the algorithm.

If the rule requires a custom algorithm (a priority-pick among eligible
slots, a least-fill assignment, a tie-break procedure), it cannot be
expressed as an inline expression and must be marked as unrecoverable:

> "Plain English: \<description of algorithm\>. Exact algorithm not fully
> recoverable — requires custom logic not expressible as an inline
> expression."

**Why this matters:** a function call like
`priority_pick_looped_competitors(row, slot_vendor=2)` is syntactically
valid Python and will pass the `Python:` tag check — but the function is
not defined in ATHENA's eval namespace. `eval()` raises a `NameError`
which is silently caught and returns `NaN`. The variable is 100% null in
synthetic output with no warning in the run log — the failure is only
detectable by comparing null rates against the seed in TANGO validation.

(Observed in practice: a set of loop-slot gate variables had
reconstruction rules written as calls to a custom priority-selection
function. All six variables were 100% null in synthetic output. The
failure produced no error or warning — it was only detected by the TANGO
missingness test showing near-0% null in synthetic vs 80–100% null in
real data. The correct action was to mark the rules as "exact algorithm
not fully recoverable" so ATHENA's routing null guard could at minimum
apply the correct null pattern, rather than silently over-populating the
variables. Note: that avoids the worse failure of a wrong guessed value,
but if these variables are within-block derived content rather than a
genuine cross-block derived gate, the better fix is reclassifying
`ddt_role = outcome` so they are populated correctly by direct donation
instead of left null — see the "Role model" section and Step 4h.)

**The expression after `Python:` must be syntactically valid Python —
not a description of what the Python should do.** Writing the logic in
plain English after the tag is the most common failure mode: the tag
format check passes, but `eval()` raises a `SyntaxError` and silently
returns `NaN`. Every expression must be testable by pasting it into a
Python interpreter with a sample `row` dict.

**Mandatory self-test for every reconstruction rule.** Before writing
a rule into the datamap, mentally evaluate it against a concrete sample
row that exercises the rule's logic — both the case where it should
return a value and the case where it should return NaN. If you cannot
mentally evaluate it, the expression is not valid inline Python and must
either be rewritten or marked unrecoverable.

Record the self-test result in the `reconstruction_rule` field alongside
the expression, as part of the plain English preamble:

```
Plain English: <description>. Self-test: row={'COL': VAL, ...} →
returns <expected result>. Python: <expression>. Sources: <cols>.
```

A rule without a self-test record will be treated as unverified. The
self-test requirement catches the most common failure: writing a
plain-English description after the `Python:` tag rather than a valid
expression — a self-test forces you to evaluate the expression, which
immediately reveals whether it is Python or English.

**Use the toolkit to run this self-test and render the record, instead
of evaluating it mentally.** Call
`tango.corr.reconstruction_check.run_reconstruction_self_test()`
(re-exported as `run_reconstruction_check()` in
`ddt_review_toolkit.py`) with the candidate expression and one or more
real sample rows pulled from the actual survey data — it actually
`eval()`s the expression under a restricted namespace (the same
builtins ATHENA's own restricted `eval()` allows) and reports the real
result or the real exception, rather than relying on a mental trace.
Pass the result to `render_reconstruction_evidence()` to produce the
exact `Plain English / Self-test / Python / Sources` text above, and
log it to the project's `EvidenceLedger`. A `SELF-TEST FAILED` result
means the expression is not valid — rewrite it and re-run the test; do
not hand-write a passing-looking record for an expression that was
never actually executed.

Common patterns and their correct Python expressions:

| Rule type | Correct Python expression |
|---|---|
| Mirror a checkbox | `1 if row.get('Q13r3') == 1 else 0` |
| Flag a routing path | `1 if row.get('Q14') == 2 else 0` |
| Flag one of several values | `1 if row.get('Q20r2') in {2,3,4,5} else 0` |
| First matching row in a loop | `next((i for i in range(1, 11) if row.get(f'Q20r{i}') == 5), float('nan'))` |
| Conditional on another derived var | `np.where(row.get('Q79') is not None and row.get('Q79') == row.get('Q79'), 1 if (row.get('primary_telematics_vendor') == 1 or row.get('current_telematics_vendorsr1') == 1) else 0, float('nan'))` |
| Null if off-path, else mirror precursor | `float('nan') if (row.get('hQ42r2') != row.get('hQ42r2')) else row.get('hQ42r2')` |

The "first matching row in a loop" pattern (fourth row above) is the
correct expression for any variable defined as "the row index N where
QXXrN equals some value". The f-string `f'QXXr{i}'` inside a `next()`
comprehension is valid Python and evaluates correctly in ATHENA's `eval()`
namespace.

If you are unsure whether an expression is valid Python, write it out
and mentally substitute a sample `row` dict — e.g.
`row = {'Q20r1': 4, 'Q20r2': 5, 'Q20r3': 3}` — and verify it returns
the expected scalar value without raising an exception.

**Reconstruction dependency ordering.** ATHENA v2.0.9+ evaluates
reconstruction rules in dependency order — if variable B's rule references
variable A, A is evaluated first. This means rules may safely reference
other reconstruct variables via `row.get('X')`. However, this only works
if the dependency is detectable from the rule string: ATHENA scans for
`row.get('X')` and `df['X']` patterns to build the dependency graph.
Use `row.get('variable_name')` (not `df.get()` or other patterns) to
reference other reconstruct variables, so the dependency is detected and
the evaluation order is correct.

### 4i. Deterministic recode/collapse detection

**A proactive scan, not a reactive one.** Every discovery path above
(presence audit, manual title recognition, the loop raw/"Final" pair,
gate-detection on missingness) either depends on a survey spec existing
or on a reviewer happening to notice a suspicious name/title. None of
them test the one thing that actually proves two variables carry the
same underlying fact: whether one variable's real *answer value* is a
deterministic function of another's, among jointly-answered rows. A
hidden variable that is simply a collapsed recode of a directly-asked
question (e.g. a 16-bracket investible-assets question and a hidden
variable that collapses its top three brackets into one, or a raw
numeric age question and a hidden age-bracket recode) will not be caught
by any of the mechanisms above unless a reviewer happens to notice the
name similarity by eye — run this scan on every project, not only when a
suspicious pair is spotted.

*Candidate generation (mechanical, run across the whole datamap):*
1. **Pre-filter.** For every pair of non-`excluded`/non-`identifier`
   variables (A, B) with sufficient jointly-answered row overlap, where
   A (the finer/raw side) is `numeric`/`categorical`/`ordinal`/`rating`
   and B (the collapsed/target side) is `categorical`/`ordinal`/`rating`
   (never `numeric` — a recode collapses into discrete categories, it
   never produces a continuous target), keep only pairs where B's
   distinct-value count is ≤ A's. A recode can only collapse categories,
   never invent new ones — this alone eliminates most non-candidate pairs
   cheaply. (A's `numeric` eligibility matters: the single most common
   real-world recode pattern is a directly-asked `numeric` question —
   raw age, raw income, raw tenure — bracketed into a hidden
   `ordinal`/`categorical` variable. Restricting A to
   categorical/ordinal/rating would silently blind this scan to exactly
   that pattern.)
2. **Determinism test.** For each surviving pair, compute
   `groupby(A)[B].nunique(dropna=True)` across jointly-answered rows. If
   every group (above a minimum-support threshold, to avoid small-n
   flukes) has exactly one unique B value, B is a deterministic function
   of A. Record the observed mapping and the match rate/support.
3. **Naming-pattern signal (priority only, never a substitute for step
   2).** A variable whose `variable_id` contains another's (e.g.
   `hS10x1` containing `S10`) ranks higher for manual review, but the
   determinism test above is the actual evidence — do not flag or clear
   a pair on name similarity alone.
Treat the output exactly as the other candidate-generator helpers in this
document: a prioritized list for manual inspection, not a verdict. A
reviewer must read the real answer labels on both sides and confirm the
mapping is a genuine semantic collapse (e.g. "top three dollar brackets
merged into one") before reclassifying anything.

**Mandatory mechanical completeness check (v3.22) — candidate generation
above was itself only prose until this was added, with no toolkit
function to call and no completion-audit hook to catch the omission.**
Close that gap the same way Step 4a/4b close theirs for plumbing/
profiling:
1. Call `ddt_review_toolkit.scan_deterministic_recode_candidates(datamap, df)`
   once, over the full datamap and the raw answer data — this check
   needs real answer values, not just datamap metadata, to run the
   determinism test.
2. Every hit must receive an explicit disposition, recorded as a
   `"Step 4i:"`-prefixed `reasoning` note on the collapsed (B) side's
   row: either confirmed as a genuine recode (and reclassified per
   "Resolving which side is which" below), or explicitly rejected as a
   coincidental correlation rather than a true recode.
3. Call `ddt_review_toolkit.find_undispositioned_recode_hits(scan_result, datamap, block_classification=manifest['block_classification'])`
   after disposing of every hit. It must return empty before Step 4i is
   considered finished. Passing `block_classification` is what lets this
   check correctly skip pairs already covered by an existing Step 6
   `co_donation_unit` grouping (see note below) — omitting it would
   produce false-positive gaps for every such pair.

*Co-donation groupings are a different, equally valid disposition — not
a gap.* If both variables in a candidate pair already appear together in
a Step 6 `block_classification` entry with
`recommendation: co_donation_unit` (e.g. the geography hierarchy:
`hCountry`/`Region_US`/`Division_US`/`Urbanicity_US`/`State_US`/`DMA`/
`MSA`/`hRegion6`), do not also force a Step 4i recode disposition on
them. A co-donation grouping already achieves Step 4i's actual goal —
internal consistency between the two variables — via a different
mechanism: both are donated together from the same respondent record,
rather than one being algebraically reconstructed from the other.
Census-style geographic hierarchies are the common case: state ->
division/region is a deterministic taxonomy mapping, but that
determinism is a fact about the taxonomy, not evidence that either side
is a *derived recode* of the other the way `hAge` is of `S1` — treating
it as one would misclassify an independently-asked (or independently
looked-up) real attribute as `reconstruct`. `find_undispositioned_recode_hits()`
takes `block_classification` as an optional argument specifically to
apply this exclusion mechanically, instead of relying on a reviewer to
remember the distinction pair-by-pair.

*Coverage gaps — do not conflate "unobserved" with "escape code."* The
determinism test in step 2 only proves a mapping for values of A that
actually occurred in the achieved sample. Before writing the
`reconstruction_rule`, diff A's *observed* values against A's *full
defined answer-code list* from the datamap (not just what happened to
show up in the data). Every defined code with zero observed support must
be individually classified, not silently defaulted:
- A recognized escape/non-substantive code (e.g. "Prefer not to answer",
  "Don't know", "Not applicable") with zero support is low-risk — falling
  through to `float('nan')` in the reconstruction expression is the
  expected, standard behavior for these, consistent with the "null if
  off-path" pattern used elsewhere in this document.
- A **substantive, real answer code** with zero observed support (e.g. a
  legitimate low-end or high-end bracket nobody happened to pick in this
  particular sample) is not the same thing and must not be handled the
  same way by default. Falling through to `float('nan')` may still be the
  correct runtime behavior (there is genuinely no evidence for what B
  would be), but this must be called out explicitly — set
  `flagged_for_review` on the reconstruct variable's row and name the
  specific uncovered code(s) in `flagged_review_note`, so a future run
  against a different sample (where that code *does* appear) does not
  silently inherit an untested assumption. Never reason "it never
  occurred, so it must be equivalent to an escape code" — a code's
  substantive/escape status is a property of the question design, not of
  whether this particular sample happened to include it.

  (This paragraph is referenced by the Step 4f-4h completion checklist
  bullet below — do not finalize a recode/collapse reconstruction rule
  without having done this coverage diff.)

*Resolving which side is which — mechanical, not arbitrary.* The pre-
filter condition (`nunique(B) ≤ nunique(A)`) fixes the direction: the
coarser/collapsed side (B) is the reconstruct target; the finer-grained
side (A) stays `outcome`/`profiling` and is synthesized normally — you
cannot derive a more detailed value from a less detailed one, so the
direction is never ambiguous once the determinism test passes. Cross-
check against the self-declared-hidden-title signal (Step 4a) as
corroboration: the collapsed side is usually also the one whose title
says "Hidden"/"Hidden in live"/etc. If the two signals disagree (the
hidden-titled variable turns out to be the *finer-grained* side), do not
auto-resolve — flag for human judgment instead.

**Before finalizing the reconstruct side's role, run the existing
secondary-gating-role check on it (Step 4f's "Two mandatory
pre-classification checks") — do not treat recode-collapse detection as
a separate track that bypasses it.** A collapsed/hidden recode is exactly
as likely to itself be a derived gate as any other reconstruct candidate
— nothing about being found via this new scan exempts it from that
check. If it is confirmed as a gate, `ddt_role = reconstruct` +
`gate_role = derived_gate` is the correct, already-valid combination (see
"Role model" above) — and is in fact the safest configuration for a
gate, since ATHENA recomputes reconstruct values from the already-
donated source in a post-synthesis pass rather than donating them
independently, making the gate's own synthetic value structurally
incapable of disagreeing with its source.

(Observed in practice: a live project's `S10` — "What is your total
amount of investible assets..." — had a hidden sibling `hS10x1` that
collapsed `S10`'s top three dollar brackets (two-million-to-five-million,
five-to-ten-million, ten-million-or-more) into a single code, confirmed
by crosstab as a 100% deterministic, zero-exception mapping. Both were
independently classified `profiling` with separate `question_group`s and
no link between them — meaning ATHENA would have donated them from two
independent donors, risking an internally inconsistent synthetic record
(e.g. `S10` says "$100K-$149,999" while `hS10x1` says the top-bracket
collapse code). The pair was found only because a reviewer noticed the
`hS10x1`/`S10` name similarity by eye — no existing mechanism would have
caught it otherwise, which is why this proactive scan was added. The same
case also surfaced the coverage-gap pitfall above: `S10`'s lowest bracket
("Less than $4,999") and its escape code ("Prefer not to answer") both
had zero respondents in the achieved sample, so neither had crosstab
support — but they are not equivalent. The escape code's absence was
left to the standard `float('nan')` fallback; the real low bracket's
absence was instead named explicitly in `flagged_for_review` /
`flagged_review_note` as an untested coverage gap, since a future wave
that does include low-asset respondents must not silently inherit an
unverified assumption about that bracket.)

(Also observed in practice, on a separate real project: a directly-
asked raw-age question, typed `numeric` — and a hidden
4-bracket age recode, typed `ordinal` — were a 100% deterministic,
zero-exception pair (bracket 1 ↔ age 25-40, 2 ↔ 41-56, 3 ↔ 57-64, 4
↔ 65-75). This pair was missed by an entire completed run: both were
independently classified `profiling` with separate `question_group`s,
the generic Type 4a demographic-confound disposition doesn't test for
deterministic value relationships (it looks for *low* correlation, the
opposite signal), and — most directly — this candidate-generation scan
had not yet been mechanized into a toolkit function at the time of that
run, so it depended entirely on a reviewer manually replicating the
pre-filter and determinism test from this prose, which did not happen.
It is also why the scan's pre-filter must admit `numeric` on the A/
finer side rather than restricting both sides to
categorical/ordinal/rating: a raw numeric question with a hidden
bracketed sibling (as above) is the single most common shape this
check exists to catch, and an A-side restricted to
categorical/ordinal/rating would have excluded it by construction,
independent of whether the scan ran at all.)


---

## SESSION A COMPLETE — Write the handoff file

**This is the final mandatory step of Session A.** It is performed after
Step 4i (deterministic recode/collapse detection) — the last step Session A
owns. Session A does NOT run Steps 5-14. Those belong entirely to Session B.

**What Session A produces before writing the handoff:**
- An intermediate enriched datamap (types, roles, gate_roles, reconstruction
  rules assigned through Step 4i) — saved to disk via `save_step_checkpoint()`
  after the final step. This is NOT the final gold datamap; Session B produces
  that at its Step 9.
- An EvidenceLedger covering the Steps 0-4 mandatory evidence records
  (gate_role, reconstruction self-tests, identity scans, precursor scans),
  written via `run_completion_audit(ledger_save_path=...)`. Session B extends
  this ledger through Steps 5-14.
- The step log (`_step_log_<project>.jsonl`) covering Steps 0-4i.

**The handoff file is NOT a checkpoint.** The checkpoint directory
(`work/_checkpoint_<project>/`) and `_resume_state_<project>.json` are
intra-session scratch state used when Session A is *interrupted mid-run*.
They are NOT deleted at the end of Session A — Session B should not look
for or use them, but they may still exist on disk. The handoff is a
deliberate, intentional inter-session export written once, at the very end
of Session A. These are two distinct mechanisms and must never be confused:

- **Checkpoints** — auto-written after each step by `save_step_checkpoint()`;
  used if Session A is *interrupted mid-run*; Session B ignores them entirely.
- **Handoff** — written once, intentionally, at the *end* of Session A;
  survives between sessions; passed to Session B by the analyst.

```python
from ddt_review_toolkit import write_handoff

# intermediate_datamap_path is the checkpoint written by save_step_checkpoint()
# after Step 4i — NOT a final gold datamap (Session B produces that at Step 9).
intermediate_datamap_path = (
    work_dir / f"_checkpoint_{project}" / f"dm_after_step_4i.csv"
)

handoff_path = write_handoff(
    project=project,
    work_dir=work_dir,
    gold_datamap_path=intermediate_datamap_path,   # Session A intermediate state
    evidence_ledger_path=ledger_save_path,          # from run_completion_audit()
    step_log_path=work_dir / f"_step_log_{project}.jsonl",
    open_items=open_items_list,                     # [] if none remain
    session_a_summary=(
        "Session A complete. <N> type changes, <N> routing gates, "
        "<N> reconstruct variables. Open items: <summarise or 'none'>."
    ),
    extra={
        "survey_data_path": str(survey_data_path),
        "datamap_input_path": str(typed_path),
        "spec_path": str(spec_path) if spec_path else None,
    },
)
print(f"Handoff written: {handoff_path}")
print("Hand this path to the Session B run.")
```

**Before closing Session A:**
- [ ] `save_step_checkpoint()` was called after Step 4i and the checkpoint file exists
- [ ] `run_completion_audit()` passed with `ledger_save_path=` set
- [ ] `write_handoff()` completed without raising
- [ ] The path printed above exists on disk
- [ ] You have stated the handoff path to the analyst so they can pass it to Session B

---

# What Session B covers

Session B (Steps 5-14) runs in a fresh conversation. It loads the handoff
file written above and continues from Step 5:

- Step 5 — Parallel loop detection
- Step 6 — Block structure and gate-conflict detection
- Step 7 — Sequence groups
- Step 7a — Question group baseline default
- Step 8 — Populate `flagged_for_review`
- Step 9 — Validate and save the enriched (gold) datamap
- Step 10 — Produce the routing manifest JSON
- Step 11 — Summarize
- Step 12 — Human review guidance
- Step 13 — Write report
- Step 14 — Post-write self-review

The Session B SKILL file is `ddt-review_session_B_v4.01`.
