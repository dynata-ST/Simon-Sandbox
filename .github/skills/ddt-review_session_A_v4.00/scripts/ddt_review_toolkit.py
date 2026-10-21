"""Reusable, project-agnostic helper functions for running the ddt-review_v_3.0 skill.

DESIGN RULE (read before editing): this module must never contain a hardcoded
question_id, variable_id, project_id, file path, or any other project-specific
literal. Every function here is a generic utility parameterized entirely by
arguments supplied by the caller at run time.

Why this file exists: steps 1-13 of SKILL.md involve a lot of mechanical,
repetitive work (stamping reasoning onto datamap rows, confirming candidate
gates against controlled columns, building tiered vendor/priority slot
variables, assembling the routing manifest JSON, running final validation).
That mechanical work is identical across projects even though the *answers*
(which qids are gates, what the priority order is, which variables are
profiling vs. outcome) are different every time and must be (re)discovered by
an analyst each run per the skill's own Step 3/4a-4g guidance.

Per-project analysis scripts should:
  1. import this module,
  2. load that project's own datamap/survey/spec,
  3. do the actual classification/gate-tracing work using these helpers plus
     fresh reasoning against this project's data and spec text, and
  4. write their own per-project output (gold datamap CSV + routing manifest
     JSON) into that project's work directory.

Per-project qid lists, vendor code maps, and manifest content are expected to
appear in the *data/output* of a run (that's unavoidable - it's literally the
finding) - they must never be pasted back into this shared module as new
hardcoded constants.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from tango.corr.value_gates import (
    classify_hub_predictors,
    detect_and_triage_value_gates,
    summarise_value_gates,
    detect_block_conflicts_batch,
    detect_respondent_specific_item_candidates,
    detect_value_subset_candidates,
    flag_type5a_block_fragmentation,
)
from tango.corr.missingness_gates import detect_missingness_gates
from tango.corr.precursor_scan import (
    scan_precursor_candidates,
    suggest_precursor_candidates,
    format_precursor_evidence_record,
)
from tango.corr.partition import (
    build_candidate_edges,
    partition_into_independent_components,
    assign_components_to_shards,
)
from tango.corr.gate_role_scan import (
    evaluate_gate_role,
    render_gate_role_evidence,
)
from tango.corr.reconstruction_check import (
    run_reconstruction_self_test,
    render_reconstruction_evidence,
)
from tango.corr.evidence_log import EvidenceLedger
from tango.prep.type_candidates import (
    detect_identifier_candidates,
    detect_type_reclassification_candidates,
    detect_datetime_candidates,
)
from tango.prep.roles_v2 import validate_gate_roles, validate_roles
from tango.prep.spec_index import (
    find_derivation_passages as _find_derivation_passages,
    build_spec_index,
    scan_self_documenting_labels,
)
from tango.prep.identity_scan import (
    scan_identity_candidates,
    render_identity_evidence,
    build_cross_slot_comparison_table,
)

# ---------------------------------------------------------------------------
# Helper maturity registry (v3.18)
#
# Replaces the single, whole-module, date-based prose caution this skill
# previously carried ("First used on a real project 2026-10-09 -- treat
# output with extra scrutiny until cross-checked"), which could not express
# that different helpers have different track records -- some have been
# re-used across many projects, some were added in the same release they're
# being used in. Tag each mandatory-evidence helper individually so
# `run_completion_audit()` can surface exactly which ones a given run relied
# on are still provisional, instead of one caution for the whole file that
# never ages even after a helper is well-proven.
# ---------------------------------------------------------------------------

HELPER_MATURITY: dict[str, dict[str, str]] = {
    "run_gate_role_check": {
        "maturity": "validated",
        "since": "v3.9",
        "note": "",
    },
    "run_reconstruction_check": {
        "maturity": "validated",
        "since": "v3.9",
        "note": "",
    },
    "run_identity_tier3_scan": {
        "maturity": "provisional",
        "since": "2026-10-09",
        "note": (
            "First used on a real project 2026-10-09; not yet cross-checked "
            "across a second independent project. Treat output with extra "
            "scrutiny until a second clean run confirms it."
        ),
    },
    "run_precursor_scan": {
        "maturity": "provisional",
        "since": "2026-10-09",
        "note": "Same caution as run_identity_tier3_scan -- first real-project use 2026-10-09.",
    },
    "build_cross_slot_comparison_table": {
        "maturity": "new",
        "since": "v3.18",
        "note": "Added v3.18 (enhancement #5); not yet used on a real project.",
    },
    "detect_type_reclassification_candidates": {
        "maturity": "validated",
        "since": "v3.1",
        "note": (
            "Step-3 escape-code-aware consecutive-run check. Fixed in v3.18: "
            "previously only tried dropping one escape-labeled code at a time, "
            "so batteries with 2+ escape codes (e.g. 98 + 100) were silently "
            "never flagged (the EDGE12 incident). Now tries dropping all "
            "escape codes together first."
        ),
    },
    "run_completion_audit": {
        "maturity": "validated",
        "since": "v3.15",
        "note": "Extended in v3.18 with the evidence-ledger gate, type-reclassification completeness scan, maturity surfacing, and flagged-row/report cross-check.",
    },
}


def get_helper_maturity(name: str) -> dict[str, str]:
    """Return the maturity tag for one helper, or a placeholder for an
    unregistered name (treat unregistered as unproven -- register it
    instead of assuming it's fine)."""
    return HELPER_MATURITY.get(
        name, {"maturity": "unknown", "since": "", "note": "not registered in HELPER_MATURITY -- add an entry"}
    )


def maturity_summary(names: Sequence[str] | None = None) -> pd.DataFrame:
    """Return a maturity-tag table for `names` (or the full registry when
    omitted), for pasting into a run's notes or surfacing via
    `run_completion_audit(helpers_used=...)`."""
    names = list(names) if names is not None else list(HELPER_MATURITY)
    rows = [{"helper": n, **get_helper_maturity(n)} for n in names]
    return pd.DataFrame(rows, columns=["helper", "maturity", "since", "note"])


# ---------------------------------------------------------------------------
# Time / formatting helpers
# ---------------------------------------------------------------------------


def now_iso() -> str:
    """Current local timestamp in ISO-8601 (for manifest `generated_at` fields)."""
    return datetime.now().astimezone().isoformat()


def stamp() -> str:
    """Filename-safe run timestamp, e.g. for gold_datamap_<project>_<stamp>.csv."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def fmt_code(val: object) -> str:
    """Render a numeric answer code without a trailing '.0' (e.g. 2.0 -> '2')."""
    if pd.isna(val):
        return ""
    try:
        num = float(val)
        if num.is_integer():
            return str(int(num))
    except Exception:
        pass
    return str(val)


def start_end_duration(start_iso: str, end_iso: str) -> str:
    """Human-readable elapsed time between two ISO timestamps, e.g. '1h 4m 12s'."""
    start = datetime.fromisoformat(start_iso)
    end = datetime.fromisoformat(end_iso)
    dur = end - start
    total_seconds = int(dur.total_seconds())
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours}h {minutes}m {seconds}s"


# ---------------------------------------------------------------------------
# Checkpoint / resume helpers
#
# These checkpoint the full, live `dm` DataFrame after each step (not just a
# step's decision/candidate tables — see SKILL.md Step 0), so a mid-run
# failure (corruption, crash, interruption) can resume from the last good
# step instead of requiring a manual rebuild from history. All scratch state
# these write lives under work/_checkpoint_<project>/ and
# work/_resume_state_<project>.json, and must be deleted once the gold
# datamap/report are validated and saved (Step 9) — never a deliverable.
# ---------------------------------------------------------------------------


def save_step_checkpoint(
    dm: pd.DataFrame,
    project: str,
    step_id: str,
    work_dir: str | Path,
    expected_rows: int | None = None,
    expected_vars: int | None = None,
) -> Path:
    """Snapshot the full current `dm` after `step_id` completes, and record it
    as the latest resumable state.

    Asserts `len(dm) == expected_rows` and `dm["variable_id"].nunique() ==
    expected_vars` first, when given — never checkpoint a state whose own
    counts are already wrong. Writes the snapshot via the same safe
    `to_csv(path, index=False)` pattern used everywhere else in this skill
    (never a manual file handle / bare `open()` write — that exact mistake
    corrupted a live datamap on a past run). Then atomically updates
    `_resume_state_<project>.json` (write to a temp file, then
    `os.replace()` over the real path) so a reader never observes a
    partially-written state file.

    Returns the path the checkpoint was written to.
    """
    if expected_rows is not None and len(dm) != expected_rows:
        raise AssertionError(
            f"save_step_checkpoint({step_id}): len(dm)={len(dm)} != expected_rows={expected_rows}"
        )
    if expected_vars is not None:
        actual_vars = dm["variable_id"].nunique()
        if actual_vars != expected_vars:
            raise AssertionError(
                f"save_step_checkpoint({step_id}): variable_id.nunique()={actual_vars} "
                f"!= expected_vars={expected_vars}"
            )

    work_dir = Path(work_dir)
    checkpoint_dir = work_dir / f"_checkpoint_{project}"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = checkpoint_dir / f"dm_after_step_{step_id}.csv"
    dm.to_csv(checkpoint_path, index=False)

    state = {
        "project": project,
        "last_completed_step": step_id,
        "checkpoint_path": str(checkpoint_path),
        "row_count": int(len(dm)),
        "var_count": int(dm["variable_id"].nunique()),
        "timestamp": now_iso(),
    }
    state_path = work_dir / f"_resume_state_{project}.json"
    tmp_path = state_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp_path.replace(state_path)
    return checkpoint_path


def load_resume_state(project: str, work_dir: str | Path) -> dict[str, Any] | None:
    """Read `_resume_state_<project>.json` if present and parseable.

    Returns `None` (never raises) if the file is missing, unreadable, or not
    valid JSON — any of these simply mean "no resumable run," the same
    starting condition as before this feature existed. The caller (Step 1)
    is responsible for re-verifying the returned `row_count`/`var_count`
    against the actual checkpoint file before trusting it.
    """
    state_path = Path(work_dir) / f"_resume_state_{project}.json"
    if not state_path.exists():
        return None
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------------------
# Datamap / dataframe helpers
# ---------------------------------------------------------------------------


def any_answered(df: pd.DataFrame, cols: Sequence[str]) -> pd.Series:
    """Row-wise: was at least one of `cols` answered (non-null)?"""
    return df[list(cols)].notna().any(axis=1)


def ensure_columns(dm: pd.DataFrame, defaults: Mapping[str, Any] | None = None) -> pd.DataFrame:
    """Add the standard ddt-review bookkeeping columns if missing, with safe defaults.

    `defaults` lets a caller add/override columns without editing this function.
    """
    out = dm.copy()
    base_defaults: dict[str, Any] = {
        "scale_exclude": "",
        "dk_code": "",
        "gate_role": "none",
        "reconstruction_rule": "",
        "reasoning": "",
        "flagged_for_review": "",
        "flagged_review_note": "",
    }
    if defaults:
        base_defaults.update(defaults)
    for col, default in base_defaults.items():
        if col not in out.columns:
            out[col] = default
        else:
            out[col] = out[col].fillna(default)
    return out


def append_reason(dm: pd.DataFrame, mask: pd.Series, text: str) -> None:
    """Append `text` to the `reasoning` column for rows selected by `mask` (in place).

    Idempotent: a row whose `reasoning` already contains this exact `text` as one of
    its " | "-joined segments is left unchanged. This guards against duplicate text
    if a script is (intentionally or accidentally) run more than once against an
    already-processed datamap -- callers should still avoid re-running end-to-end
    against saved output, but a single stray re-run no longer corrupts `reasoning`.
    """
    if not mask.any():
        return
    current = dm.loc[mask, "reasoning"].fillna("").astype(str)
    already_has_text = current.map(lambda s: text in s.split(" | "))
    to_update = mask.copy()
    to_update.loc[mask] = ~already_has_text.values
    if not to_update.any():
        return
    current_upd = dm.loc[to_update, "reasoning"].fillna("").astype(str)
    dm.loc[to_update, "reasoning"] = np.where(
        current_upd.str.strip().eq(""),
        text,
        current_upd + " | " + text,
    )


def set_type(
    dm: pd.DataFrame,
    qids: Sequence[str],
    new_type: str,
    reason: str,
    allow_text_source: bool = False,
) -> None:
    """Set ddt_type for every row whose question_id is in `qids` (Step 3), logging `reason`.

    Skips open-end ("...oe") variable_ids, which should keep their original
    type regardless of the parent question's classification. By default also
    skips rows currently typed `text`, since most Step 3 reclassifications
    should not touch genuine free-text. The one legitimate exception is Step
    3c's `text` -> `datetime` reclassification, which targets exactly those
    rows - pass `allow_text_source=True` there, otherwise the call silently
    no-ops and leaves `ddt_type` unchanged (caught by
    `run_completion_audit()` if missed).
    """
    mask = (
        dm["question_id"].astype(str).isin(list(qids))
        & ~dm["variable_id"].astype(str).str.endswith("oe")
    )
    if not allow_text_source:
        mask &= dm["question_type"].astype(str).str.lower().ne("text")
    changed = mask & dm["ddt_type"].astype(str).ne(new_type)
    dm.loc[mask, "ddt_type"] = new_type
    append_reason(dm, changed, reason)


def set_role(dm: pd.DataFrame, mask: pd.Series, new_role: str, reason: str) -> None:
    """Set ddt_role for rows selected by `mask` (Step 4a-4c), logging `reason`."""
    changed = mask & dm["ddt_role"].astype(str).ne(new_role)
    dm.loc[mask, "ddt_role"] = new_role
    append_reason(dm, changed, reason)


def set_gate_role(dm: pd.DataFrame, mask: pd.Series, new_gate_role: str, reason: str) -> None:
    """Set gate_role for rows selected by `mask` (Step 4f/4g), logging `reason`.

    Caller is responsible for applying the Step 4g null-pattern-vs-value-input
    test (see `classify_mirror_vs_gate` below) before calling this with
    gate_role="derived_gate" - only variables whose *own nullness* predicts a
    downstream battery should receive derived_gate; pure source/mirror
    variables that merely feed another variable's value should stay "none".
    """
    changed = mask & dm["gate_role"].astype(str).ne(new_gate_role)
    dm.loc[mask, "gate_role"] = new_gate_role
    append_reason(dm, changed, reason)


def set_reconstruction(
    dm: pd.DataFrame,
    mask: pd.Series,
    text: str,
    reason: str,
    flagged: bool = False,
    note: str = "",
) -> None:
    """Set reconstruction_rule text for rows selected by `mask` (Step 4h), logging `reason`.

    If `flagged` is True, also sets flagged_for_review=TRUE and flagged_review_note=note
    (Step 8) - use this whenever the reconstruction is only partially confirmed.
    """
    changed = mask & dm["reconstruction_rule"].astype(str).ne(text)
    dm.loc[mask, "reconstruction_rule"] = text
    append_reason(dm, changed, reason)
    if flagged:
        dm.loc[mask, "flagged_for_review"] = "TRUE"
        dm.loc[mask, "flagged_review_note"] = note


def question_vars(dm: pd.DataFrame, qid: str) -> list[str]:
    """All variable_ids belonging to a given question_id, in datamap order."""
    return dm.loc[dm["question_id"].astype(str).eq(qid), "variable_id"].drop_duplicates().tolist()


def code_label_map(dm: pd.DataFrame, qid: str) -> dict[int, str]:
    """Map a question's integer answer codes to their answer_label text.

    Useful for turning e.g. a vendor/brand code list into a code->name dict
    without hardcoding the codes or names anywhere.
    """
    sub = dm[dm["question_id"].astype(str).eq(qid)][["answer_code", "answer_label"]].dropna()
    out: dict[int, str] = {}
    for _, row in sub.iterrows():
        code = int(float(row["answer_code"]))
        out[code] = str(row["answer_label"])
    return out


# ---------------------------------------------------------------------------
# Step 4f/4g: gate discovery and gate-vs-mirror classification
# ---------------------------------------------------------------------------


def run_value_gate_scan(
    df: pd.DataFrame, datamap: pd.DataFrame | None = None, **kwargs: Any
) -> dict[str, pd.DataFrame]:
    """Thin convenience wrapper around the skill-mandated vectorized gate pre-screen.

    Runs `detect_and_triage_value_gates` and returns its triage buckets
    (e.g. normal / unregistered_hub / known_gate_hub_excluded / dropped_small_n /
    dropped_degenerate). Pass threshold/min_n/max_fanout/etc. via **kwargs to
    tune sensitivity; none of this requires knowing any variable names ahead
    of time. Always run this before manually tracing individual candidates
    (Step 4f mandates the vectorized pass first).
    """
    return detect_and_triage_value_gates(df, datamap=datamap, **kwargs)


def summarise_gate_candidates(gates: pd.DataFrame) -> pd.DataFrame:
    """Convenience wrapper around `summarise_value_gates` for a triage bucket."""
    return summarise_value_gates(gates)


def classify_hub_fanout(
    rows: pd.DataFrame, datamap: pd.DataFrame | None = None, **kwargs: Any
) -> pd.DataFrame:
    """Convenience wrapper around `classify_hub_predictors` for the unregistered_hub bucket.

    Helps separate independent real gates from lineage/fanout artifacts of an
    already-registered gate (the dominant-gate-obscures-everything-else
    failure mode the skill warns about).
    """
    return classify_hub_predictors(rows, datamap=datamap, **kwargs)


def run_full_prescreen(
    df: pd.DataFrame,
    datamap: pd.DataFrame,
    blocks: Mapping[str, Sequence[str]],
    derived_gates: Sequence[Mapping[str, Any]] = (),
    block_membership: Mapping[str, str] | None = None,
    type_min_codes: int = 3,
    type_max_codes: int = 15,
    identifier_min_unique_ratio: float = 0.98,
    gate_threshold: float = 0.9,
    gate_min_na_rate: float = 0.01,
    gate_max_predictor_categories: int = 12,
    gate_min_n: int = 10,
    gate_max_dependent_null_rate: float = 0.90,
    gate_max_fanout: int = 8,
    gate_confirm_threshold: float = 0.99,
    block_corr_threshold: float = 0.3,
    block_null_spread_threshold: float = 0.3,
    block_numeric_method: str = 'pearson',
    block_min_group_size: int = 10,
    subset_containment_threshold: float = 0.98,
    subset_min_n: int = 30,
    respondent_specific_min_n: int = 30,
) -> dict[str, pd.DataFrame]:
    """Run the main reusable Step-3/Step-4f/Step-6 candidate helpers together.

    This is a convenience batch wrapper only: it runs the project-agnostic
    pre-screens up front, returns their outputs untouched (except converting
    identifier candidate names to a one-column DataFrame for consistency), and
    leaves all confirmation/interpretation to the caller per SKILL.md.
    """
    inferred_membership = dict(block_membership or {})
    if not inferred_membership:
        for block_name, cols in blocks.items():
            for col in cols:
                inferred_membership[str(col)] = str(block_name)

    gate_results = detect_and_triage_value_gates(
        df,
        datamap=datamap,
        threshold=gate_threshold,
        min_na_rate=gate_min_na_rate,
        max_predictor_categories=gate_max_predictor_categories,
        min_n=gate_min_n,
        max_dependent_null_rate=gate_max_dependent_null_rate,
        max_fanout=gate_max_fanout,
        confirm_threshold=gate_confirm_threshold,
    )

    return {
        'type_reclassification_candidates': detect_type_reclassification_candidates(
            datamap,
            min_codes=type_min_codes,
            max_codes=type_max_codes,
        ),
        'identifier_candidates': pd.DataFrame(
            {'variable_id': detect_identifier_candidates(df, identifier_min_unique_ratio)}
        ),
        'value_gate_normal': gate_results['normal'],
        'value_gate_unregistered_hub': gate_results['unregistered_hub'],
        'value_gate_known_gate_hub_excluded': gate_results['known_gate_hub_excluded'],
        'value_gate_known_gate_partial_residual': gate_results[
            'known_gate_partial_residual'
        ],
        'value_gate_dropped_small_n': gate_results['dropped_small_n'],
        'value_gate_dropped_degenerate': gate_results['dropped_degenerate'],
        'block_conflict_candidates': detect_block_conflicts_batch(
            df,
            dict(blocks),
            corr_threshold=block_corr_threshold,
            null_spread_threshold=block_null_spread_threshold,
            numeric_method=block_numeric_method,
            min_group_size=block_min_group_size,
        ),
        'type5a_fragmentation_candidates': flag_type5a_block_fragmentation(
            list(derived_gates),
            inferred_membership,
        ),
        'value_subset_candidates': detect_value_subset_candidates(
            df,
            dict(blocks),
            containment_threshold=subset_containment_threshold,
            min_n=subset_min_n,
        ),
        'respondent_specific_item_candidates': (
            detect_respondent_specific_item_candidates(
                df,
                dict(blocks),
                min_n=respondent_specific_min_n,
            )
        ),
    }


def confirm_gate(
    df: pd.DataFrame,
    predicate: pd.Series,
    controlled_cols: Sequence[str],
    min_n: int = 10,
) -> dict[str, Any]:
    """Generic Step 4f candidate-gate confirmation: how well does a boolean
    `predicate` (e.g. df['<some column>'] == <some value>) explain the
    presence/absence of `controlled_cols`?

    Returns a dict with sample sizes and match rate so the analyst can decide
    whether the evidence clears the skill's confirm_threshold / min_n guards,
    without hardcoding any column name inside this helper.
    """
    controlled = list(controlled_cols)
    answered = any_answered(df, controlled)
    n = int(len(df))
    if n == 0:
        return {"n": 0, "match_rate": float("nan"), "matches": 0, "mismatches": 0}
    match = (predicate.fillna(False) == answered.fillna(False))
    matches = int(match.sum())
    return {
        "n": n,
        "matches": matches,
        "mismatches": n - matches,
        "match_rate": matches / n if n else float("nan"),
        "predicate_true_n": int(predicate.fillna(False).sum()),
        "controlled_answered_n": int(answered.sum()),
        "meets_min_n": int(predicate.fillna(False).sum()) >= min_n,
    }


def classify_mirror_vs_gate(
    df: pd.DataFrame,
    candidate_col: str,
    downstream_cols: Sequence[str],
) -> dict[str, Any]:
    """Step 4g null-pattern-vs-value-input test, generalized.

    A candidate derived/hidden variable should only be registered as
    gate_role="derived_gate" if its OWN nullness pattern predicts whether
    `downstream_cols` were answered (the null-pattern test). If the variable
    is always populated (never null) whenever the respondent reached that
    part of the survey, and only its *value* feeds another variable's
    computation, it is a source/mirror and should stay gate_role="none"
    (the value-input test).

    Returns a dict with:
      - own_null_rate: fraction of rows where candidate_col is null
      - downstream_answered_rate_when_null / when_not_null
      - null_pattern_predicts_downstream: bool recommendation
      - recommendation: "derived_gate" or "none" (analyst should still confirm)
    """
    if candidate_col not in df.columns:
        raise KeyError(f"{candidate_col!r} not found in dataframe")
    is_null = df[candidate_col].isna()
    answered = any_answered(df, list(downstream_cols))
    own_null_rate = float(is_null.mean())
    rate_when_null = float(answered[is_null].mean()) if is_null.any() else float("nan")
    rate_when_not_null = float(answered[~is_null].mean()) if (~is_null).any() else float("nan")
    # If the candidate is virtually never null, its own nullness can't be
    # gating anything - it's a mirror/source at best.
    predicts = (
        own_null_rate > 0.01
        and not pd.isna(rate_when_null)
        and not pd.isna(rate_when_not_null)
        and abs(rate_when_not_null - rate_when_null) >= 0.5
    )
    return {
        "own_null_rate": own_null_rate,
        "downstream_answered_rate_when_null": rate_when_null,
        "downstream_answered_rate_when_not_null": rate_when_not_null,
        "null_pattern_predicts_downstream": predicts,
        "recommendation": "derived_gate" if predicts else "none",
    }


# ---------------------------------------------------------------------------
# Step 4h: tiered priority slot reconstruction (loop/slot identity variables)
# ---------------------------------------------------------------------------


def assign_priority_slots(
    df: pd.DataFrame,
    eligibility_cols_by_code: Mapping[Any, str],
    priority_order: Sequence[Any],
    n_slots: int,
) -> pd.DataFrame:
    """Generic tiered-priority slot assignment for "select up to N from: ...,
    prioritizing tier 1 over tier 2..." style derivations (e.g. a looped
    competitor set, an NPS vendor loop, a KPC vendor loop).

    Parameters
    ----------
    eligibility_cols_by_code:
        Maps each candidate code/identity (e.g. a vendor code) to the
        dataframe column that is truthy (1/True) when that code is eligible
        for this respondent. Supplied entirely by the caller - no codes are
        hardcoded here.
    priority_order:
        The codes in `eligibility_cols_by_code`, ordered highest-priority
        first. Ties within a tier should be pre-ordered by the caller
        according to whatever the spec/data actually confirms.
    n_slots:
        Maximum number of slots to fill per respondent.

    Returns a DataFrame with columns slot_1..slot_n (same index as `df`),
    containing the selected code for that slot or NaN if no more eligible
    codes remain.
    """
    slot_cols = {f"slot_{i}": pd.Series(np.nan, index=df.index, dtype=object) for i in range(1, n_slots + 1)}
    out = pd.DataFrame(slot_cols, index=df.index)
    for idx in df.index:
        picked: list[Any] = []
        for code in priority_order:
            if len(picked) >= n_slots:
                break
            col = eligibility_cols_by_code.get(code)
            if col is None or col not in df.columns:
                continue
            val = df.at[idx, col]
            if pd.notna(val) and bool(val):
                picked.append(code)
        for slot_i, code in enumerate(picked, start=1):
            out.at[idx, f"slot_{slot_i}"] = code
    return out


# ---------------------------------------------------------------------------
# Step 4a: survey-plumbing candidate sweep (mandatory mechanical completeness
# check, v3.20 — see SKILL.md Step 4a for the full rule this mechanizes)
# ---------------------------------------------------------------------------

DEFAULT_PLUMBING_TERMS = (
    # Timing/duration paradata
    r"\bloi\b", r"length of interview", r"duration", r"\bseconds\b",
    r"total interview time", r"\btime data\b", r"\bdata node\b",
    # Quality-control/attrition flags
    r"\bstatus\b", r"qc flag", r"quality flag", r"\bflag\b", r"speeder",
    r"\bracer\b", r"overquota", r"terminat", r"reason for removal",
    r"straightlin",
    # Panel/source/channel metadata
    r"participant source", r"channel information", r"list=",
    # Server/URL-derived geolocation
    r"country from url",
    # Survey-build/version trackers
    r"project version", r"stub .*qualifying", r"\bchange \d+\b",
    # Sampling-plan/quota/weighting-group codes
    r"rep.*punch", r"augment.*punch", r"oversample.*punch",
    r"sample cell", r"quota group", r"stratum code", r"weighting group",
    # Self-declared non-respondent-facing (category-agnostic fallback)
    r"hidden question", r"\bhidden\b", r"programmer use only",
    r"do not display", r"system variable",
    # Mechanical starting-point terms named in SKILL.md Step 4a
    r"\bsource\b", r"\bchannel\b", r"\btime\b", r"dropout", r"\btrack\b",
    r"\bversion\b", r"\bnode\b", r"\bquota\b", r"\burl\b", r"\brecord\b",
    r"identifier",
)


def scan_plumbing_candidates(
    dm: pd.DataFrame,
    terms: Sequence[str] | None = None,
    title_col: str = "question_title",
) -> pd.DataFrame:
    """Mechanically sweep every variable's question_title for Step 4a
    survey-plumbing signal terms (timing/QC-flag/panel-source/version/
    quota-punch categories, plus the self-declared-hidden fallback).

    This is a *candidate* sweep, not a verdict — Step 4a still requires
    real-value corroboration before excluding a hit (see the
    `Q38_Time`/`Q38_Order` warning in SKILL.md: identical boilerplate
    titles can cover genuinely different content). Its purpose is
    completeness, not precision: every hit this returns must receive an
    explicit disposition — `ddt_role == 'excluded'` with a `reasoning` note
    citing the matched category/term and the real-value check, or a
    `reasoning` note explicitly confirming it is *not* plumbing and why —
    before Step 4a is considered finished. Pair with
    `find_undispositioned_plumbing_hits()` to mechanically confirm none
    were left unaddressed.

    Returns one row per (variable_id, matched_term) pair with the
    variable's current ddt_role/gate_role/reasoning, deduplicated to one
    row per variable_id by the caller if only the distinct hit list is
    needed.
    """
    pattern_list = list(terms or DEFAULT_PLUMBING_TERMS)
    var_df = dm.drop_duplicates(subset=["variable_id"]).copy()
    titles = var_df.get(title_col, pd.Series(dtype=str)).astype(str)

    rows = []
    for pat in pattern_list:
        hit_mask = titles.str.contains(pat, case=False, regex=True, na=False)
        for _, row in var_df.loc[hit_mask].iterrows():
            rows.append({
                "variable_id": row.get("variable_id"),
                "question_title": row.get(title_col),
                "matched_term": pat,
                "ddt_role": row.get("ddt_role"),
                "gate_role": row.get("gate_role"),
                "reconstruction_rule": row.get("reconstruction_rule"),
                "reasoning": row.get("reasoning"),
            })
    out = pd.DataFrame(rows, columns=[
        "variable_id", "question_title", "matched_term",
        "ddt_role", "gate_role", "reconstruction_rule", "reasoning",
    ])
    if out.empty:
        return out
    return out.sort_values(["variable_id", "matched_term"]).reset_index(drop=True)


def find_undispositioned_plumbing_hits(scan_result: pd.DataFrame) -> pd.DataFrame:
    """Reduce `scan_plumbing_candidates()` output to one row per variable_id
    that is still unresolved.

    A hit counts as already-resolved (and is excluded from the return) if
    any one of these holds:
      1. `ddt_role == 'excluded'` (disposed of as plumbing), or
      2. `reasoning` contains a "Step 4a" disposition note (the required
         prefix convention for an explicit not-plumbing confirmation), or
      3. `ddt_role == 'reconstruct'` AND `reconstruction_rule` is
         populated — a title that self-declares "Hidden" can legitimately
         be real, substantive, hidden *derived* content rather than
         plumbing (e.g. a hidden asset-band variable mirroring a source
         question), and Step 4h's reconstruction-rule authoring is itself
         a complete, evidenced disposition of that hit. Do not re-flag a
         variable Step 4h already resolved just because its own note
         doesn't literally say "Step 4a" — these are two different valid
         resolution paths for the same title-level signal, not one
         superseding the other.

    This is the mandatory Step 4a completeness gate. Every row this
    returns is a title-level plumbing-pattern hit that has no visible
    evidence of ever having been reviewed under *any* of the three paths
    above — Step 4a is not finished while this returns any rows. An empty
    return does not mean every hit was correctly excluded; it only
    confirms every hit was looked at and given an explicit, logged
    disposition (which may legitimately be "not plumbing, confirmed by
    real values" or "not plumbing, it's real derived content — see its
    Step 4h reconstruction rule instead").
    """
    if scan_result.empty:
        return scan_result
    dedup = scan_result.drop_duplicates(subset=["variable_id"]).copy()
    reasoning = dedup["reasoning"].astype(str)
    recon_rule = dedup.get("reconstruction_rule", pd.Series(dtype=str)).astype(str)
    has_disposition_note = reasoning.str.contains("Step 4a", case=False, na=False)
    is_excluded = dedup["ddt_role"].astype(str) == "excluded"
    is_resolved_reconstruct = (
        (dedup["ddt_role"].astype(str) == "reconstruct")
        & recon_rule.str.strip().replace({"nan": "", "None": ""}).ne("")
    )
    resolved = is_excluded | has_disposition_note | is_resolved_reconstruct
    return dedup.loc[~resolved].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Step 4a/Tier 2: survey-spec hidden-variable citation check (mandatory
# mechanical completeness check, v3.20 — see SKILL.md "Behavior with and
# without a survey spec" / Step 4a for the full rule this mechanizes)
# ---------------------------------------------------------------------------

DEFAULT_SPEC_DECLARATION_PATTERNS = (
    r"HIDDEN VARIABLE\s+(\w+)",
    r"Flag\s+(\w+)\s*:",
    r"Set\s+(\w+)\s+to\b",
)


def extract_spec_hidden_declarations(
    spec_text: str,
    patterns: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Mechanically sweep raw survey-spec text for every self-documenting
    hidden/derived-variable declaration (e.g. "HIDDEN VARIABLE hS10 BASED
    ON S10...", "Flag QC1: If QC = 4 OR 5...", "Set hSegment to...").

    This exists because the spec is Tier 2 evidence (see SKILL.md's
    "Behavior with and without a survey spec" table) that was, before
    v3.20, only consulted opportunistically for hard/ambiguous cases
    (observed in practice: the `hS17r*` family cited the spec explicitly,
    but `hS10`/`hSegment`/`hAdAware`/`hBrandLinkage`/`FlagQC1` all had
    equally explicit spec declarations that were never surfaced or cited
    — those classifications were made from data inference alone even
    though direct textual proof was sitting in the spec file the whole
    run). A declaration found here is not itself a verdict — the spec's
    own name for a variable can drift from the fielded `variable_id`
    (same alias risk documented under Step 4e) — it is a candidate
    citation to be matched against the datamap and then read in full
    before being treated as evidence.

    Returns one row per (line, pattern) match: the spec-literal variable
    name as captured, the matched pattern, and the full source line/quote
    for direct citation in a `reasoning` note.
    """
    pattern_list = list(patterns or DEFAULT_SPEC_DECLARATION_PATTERNS)
    lines = [ln.strip() for ln in str(spec_text).splitlines() if ln.strip()]

    rows = []
    for pat in pattern_list:
        compiled = re.compile(pat, re.IGNORECASE)
        for line in lines:
            m = compiled.search(line)
            if m:
                rows.append({
                    "spec_variable_name": m.group(1),
                    "matched_pattern": pat,
                    "quote": line,
                })
    out = pd.DataFrame(rows, columns=["spec_variable_name", "matched_pattern", "quote"])
    if out.empty:
        return out
    return out.drop_duplicates(subset=["spec_variable_name", "quote"]).reset_index(drop=True)


def _normalize_var_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def find_undocumented_spec_hidden_vars(
    dm: pd.DataFrame,
    declarations: pd.DataFrame,
    variable_col: str = "variable_id",
    reasoning_col: str = "reasoning",
) -> pd.DataFrame:
    """Cross-reference `extract_spec_hidden_declarations()` output against
    the datamap and surface every declared variable that (a) has a
    plausible match among the datamap's `variable_id` values, and (b)
    whose current `reasoning` does not mention the spec at all.

    Matching is deliberately loose (normalized substring containment in
    either direction, e.g. spec name "QC1" matches fielded `FlagQC1`) —
    like `scan_plumbing_candidates()`, this is a candidate sweep for
    completeness, not a precision tool: every match it returns still
    requires a human read of the quoted spec line before being cited as
    evidence, and a candidate match is never proof of equivalence on its
    own (same standard as Step 4e's alias-check requirement).

    This is the mandatory Tier-2-evidence completeness gate: a variable
    matched here whose `reasoning` has no "spec" mention was classified
    from data inference alone even though the spec directly names it —
    it must be re-reviewed citing the quoted spec line before Step 4a/4h
    is considered finished for that variable. An empty return does not
    mean every spec declaration was used correctly; it only confirms
    every declaration with a plausible datamap match has *some* spec
    citation on record.
    """
    if declarations.empty:
        return declarations
    var_df = dm.drop_duplicates(subset=[variable_col]).copy()
    var_ids = var_df[variable_col].astype(str).tolist()
    normalized_ids = {v: _normalize_var_name(v) for v in var_ids}

    rows = []
    for _, decl in declarations.drop_duplicates(subset=["spec_variable_name"]).iterrows():
        norm_spec_name = _normalize_var_name(decl["spec_variable_name"])
        if not norm_spec_name:
            continue
        matches = [
            vid for vid, norm_vid in normalized_ids.items()
            if norm_spec_name in norm_vid or norm_vid in norm_spec_name
        ]
        for vid in matches:
            var_row = var_df.loc[var_df[variable_col].astype(str) == vid].iloc[0]
            reasoning = str(var_row.get(reasoning_col, ""))
            if "spec" in reasoning.lower():
                continue
            rows.append({
                "variable_id": vid,
                "spec_variable_name": decl["spec_variable_name"],
                "quote": decl["quote"],
                "ddt_role": var_row.get("ddt_role"),
                "reasoning": var_row.get(reasoning_col),
            })
    out = pd.DataFrame(rows, columns=[
        "variable_id", "spec_variable_name", "quote", "ddt_role", "reasoning",
    ])
    if out.empty:
        return out
    return out.sort_values(["variable_id", "spec_variable_name"]).reset_index(drop=True)


def find_missing_spec_declared_variables(
    dm: pd.DataFrame,
    declarations: pd.DataFrame,
    variable_col: str = "variable_id",
) -> pd.DataFrame:
    """Mechanize the core completeness test of Step 4e's presence audit:
    for every spec-declared variable name, does *any* plausible match exist
    in the datamap at all (by the same normalized-substring-containment
    standard as `find_undocumented_spec_hidden_vars`)?

    Returns one row per declared name with zero plausible datamap matches
    — these are the presence-audit candidates Step 4e requires you to
    resolve one of two ways before concluding: (a) a data-confirmed alias
    under a different fielded name (crosstab the candidate's value/null
    pattern against what the spec says it should compute — a name
    collision alone is not proof), or (b) genuinely absent and must be
    reconstructed as a new column. Never leave a row this returns
    unresolved.

    Reuses `extract_spec_hidden_declarations()`'s output, so it only
    covers the structured declaration patterns that function captures
    (`HIDDEN VARIABLE X`, `Flag X:`, `Set X to`) — it does NOT replace
    Step 4e's own "deliberately broad net" requirement to re-scan every
    bolded lead sentence for phrasings these patterns don't capture (e.g.
    `"Select up to N from: ..."`, which names a source list rather than a
    single derived-variable identifier and so cannot be reliably
    name-captured the same way). Treat this as completeness for the named
    subset, not a substitute for the broader manual sweep.
    """
    if declarations.empty:
        return declarations
    var_ids = dm.drop_duplicates(subset=[variable_col])[variable_col].astype(str).tolist()
    normalized_ids = [_normalize_var_name(v) for v in var_ids]

    rows = []
    for _, decl in declarations.drop_duplicates(subset=["spec_variable_name"]).iterrows():
        norm_spec_name = _normalize_var_name(decl["spec_variable_name"])
        if not norm_spec_name:
            continue
        has_match = any(
            norm_spec_name in norm_vid or norm_vid in norm_spec_name
            for norm_vid in normalized_ids
        )
        if not has_match:
            rows.append({
                "spec_variable_name": decl["spec_variable_name"],
                "quote": decl["quote"],
            })
    out = pd.DataFrame(rows, columns=["spec_variable_name", "quote"])
    if out.empty:
        return out
    return out.sort_values("spec_variable_name").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Step 4b: profiling-candidate completeness check (mandatory mechanical
# completeness check, v3.20 — see SKILL.md Step 4b for the full rule this
# mechanizes)
# ---------------------------------------------------------------------------

DEFAULT_PROFILING_TERMS = (
    # Geographic taxonomy (Step 4b's closed geographic-unit list)
    r"\bcountry\b", r"\bstate\b", r"\bprovince\b", r"\bregion\b",
    r"\bdivision\b", r"\bdma\b", r"\bmsa\b", r"\burbanicity\b",
    r"\bcounty\b", r"\bzip\b", r"\bpostal\b", r"\bterritory\b",
    r"\bgeograph\w*\b",
    # Demographic/firmographic taxonomy
    r"\bdemographic\w*\b", r"\bfirmographic\w*\b", r"\bgender\b",
    r"\bage\b", r"\bethnicity\b", r"\brace\b", r"hispanic", r"latino",
    r"\bincome\b", r"\beducation\b", r"\bemployment\b", r"\bindustry\b",
    r"\bsegment\b", r"\bhousehold\b", r"\boccupation\b",
    # Birth-year phrasings of age (e.g. "In which year were you born?") --
    # these are demographic age questions that `\bage\b` alone misses
    # because the word "age" never appears in the title (QC2 incident).
    # Deliberately narrow (not a bare `\byear\b`) to avoid flooding the
    # sweep with unrelated tenure/usage/model-year questions.
    r"\bborn\b", r"\bbirth\b",
    # Step 3 reasoning-language phrasings named in the v3.20 cross-check
    # (the S4/AP2x1 incident: these appeared in Step 3 `reasoning`, not in
    # question_title, so this scan must cover both columns)
    r"nominal demographic category", r"derived segment",
)


def scan_profiling_candidates(
    dm: pd.DataFrame,
    terms: Sequence[str] | None = None,
    title_cols: Sequence[str] = ("question_title", "variable_label", "reasoning"),
) -> pd.DataFrame:
    """Mechanically sweep every variable's question_title/variable_label/
    reasoning for Step 4b geographic/demographic/firmographic signal terms,
    including the Step-3-reasoning-language phrasings that motivated the
    v3.20 cross-check.

    This exists because the v3.20 cross-check it mechanizes was itself
    only prose before this function was added: "re-scan every variable's
    own reasoning text from Step 3" depends entirely on a reviewing agent
    remembering to actually do that read, the same gap Step 4a's plumbing
    sweep closed for exclusion candidates. (Observed in practice, same
    project: `S4` and `AP2x1` were each typed in Step 3 with `reasoning`
    naming them "nominal demographic category," yet neither was picked up
    by a candidate-list pass scoped to question_title/screener-ID
    patterns — only a column that also scans `reasoning` text would have
    caught them.)

    Like `scan_plumbing_candidates()`, this is a candidate sweep, not a
    verdict — every hit still needs the attitudinal-KPI-exception judgment
    Step 4b describes before being finalized as `profiling` or kept as
    `outcome`. Pair with `find_undispositioned_profiling_hits()` to
    mechanically confirm every hit received an explicit disposition.

    Returns one row per (variable_id, matched_term, matched_column) hit
    with the variable's current ddt_role/gate_role/reasoning.
    """
    pattern_list = list(terms or DEFAULT_PROFILING_TERMS)
    var_df = dm.drop_duplicates(subset=["variable_id"]).copy()

    rows = []
    for col in title_cols:
        text = var_df.get(col, pd.Series(dtype=str)).astype(str)
        for pat in pattern_list:
            hit_mask = text.str.contains(pat, case=False, regex=True, na=False)
            for _, row in var_df.loc[hit_mask].iterrows():
                rows.append({
                    "variable_id": row.get("variable_id"),
                    "matched_column": col,
                    "matched_term": pat,
                    "ddt_role": row.get("ddt_role"),
                    "gate_role": row.get("gate_role"),
                    "reasoning": row.get("reasoning"),
                })
    out = pd.DataFrame(rows, columns=[
        "variable_id", "matched_column", "matched_term",
        "ddt_role", "gate_role", "reasoning",
    ])
    if out.empty:
        return out
    return out.sort_values(["variable_id", "matched_column", "matched_term"]).reset_index(drop=True)


def find_undispositioned_profiling_hits(scan_result: pd.DataFrame) -> pd.DataFrame:
    """Reduce `scan_profiling_candidates()` output to one row per variable_id
    that is still unresolved.

    A hit counts as already-resolved (and is excluded from the return) if
    any one of these holds:
      1. `ddt_role == 'profiling'` (the Step 4b default was applied), or
      2. `reasoning` contains a "Step 4b" disposition note (the required
         prefix convention for an explicit attitudinal-KPI exception that
         keeps the variable `outcome`), or
      3. `ddt_role == 'reconstruct'` AND `gate_role == 'derived_gate'` —
         Step 4b's hard constraint: a derived profiling variable that also
         gates other questions must move to `reconstruct`/`derived_gate`,
         not stay `profiling` with an implied-but-unrecorded gate. This is
         itself the disposition; it does not also need a `"Step 4b"` note.

    This is the mandatory Step 4b completeness gate, mirroring
    `find_undispositioned_plumbing_hits()`. An empty return does not mean
    every hit was correctly classified; it only confirms every hit was
    looked at and given an explicit, logged disposition.
    """
    if scan_result.empty:
        return scan_result
    dedup = scan_result.drop_duplicates(subset=["variable_id"]).copy()
    reasoning = dedup["reasoning"].astype(str)
    has_disposition_note = reasoning.str.contains("Step 4b", case=False, na=False)
    is_profiling = dedup["ddt_role"].astype(str) == "profiling"
    is_resolved_derived_gate = (
        (dedup["ddt_role"].astype(str) == "reconstruct")
        & (dedup["gate_role"].astype(str) == "derived_gate")
    )
    resolved = is_profiling | has_disposition_note | is_resolved_derived_gate
    return dedup.loc[~resolved].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Step 4i: deterministic recode/collapse detection (mandatory mechanical
# completeness check, v3.20's content, mechanized here — see SKILL.md
# "4i. Deterministic recode/collapse detection" for the full rule this
# mechanizes)
# ---------------------------------------------------------------------------

def scan_deterministic_recode_candidates(
    dm: pd.DataFrame,
    df: pd.DataFrame,
    min_group_support: int = 10,
    min_joint_support: int = 30,
) -> pd.DataFrame:
    """Mechanically sweep every eligible variable pair for a deterministic
    recode/collapse relationship (Step 4i), closing the one gap none of the
    other candidate-generators test: whether one variable's real *answer
    value* is a function of another's, among jointly-answered rows.

    This exists because, like Step 4a/4b's plumbing/profiling sweeps before
    their own mechanization, this check was previously only prose — "run
    this scan on every project" depended entirely on a reviewing agent
    remembering to hand-roll the pre-filter + determinism test from a
    description, with no toolkit function to call and no completion-audit
    hook to catch the omission. (Observed in practice, same project as the
    plumbing/profiling gaps above: `S1` — a directly-asked age question —
    and `hAge` — its hidden bracket-recode sibling — are a 100%
    deterministic, zero-exception pair. Both were independently classified
    `profiling` with separate `question_group`s and no link between them,
    via the generic Type 4a demographic-confound disposition, which tests
    for *low* correlation, not a deterministic recode relationship, and so
    is structurally blind to this exact pattern.)

    Algorithm (per SKILL.md Step 4i):
      1. Pre-filter. For every ordered pair of non-`excluded`/
         non-`identifier` variables (A, B) with at least
         `min_joint_support` jointly-answered rows, where A (the finer/raw
         side) is `numeric`/`categorical`/`ordinal`/`rating` and B (the
         collapsed/target side) is `categorical`/`ordinal`/`rating` (never
         `numeric` -- a recode collapses into discrete categories, it
         never produces a continuous target), keep only pairs where B's
         distinct-value count is <= A's (a recode can only collapse
         categories, never invent new ones) and both sides have >= 2
         distinct values (a constant column is not a meaningful recode
         target).
      2. Determinism test. For each surviving pair, group jointly-answered
         rows by A and count B's distinct values per group, counting only
         groups with at least `min_group_support` rows (to avoid small-n
         flukes). If every qualifying group has exactly one distinct B
         value, B is a deterministic function of A for this sample; record
         the match rate (fraction of rows in qualifying groups) and support.
      3. Naming-pattern signal (priority only, never a substitute for step
         2). Flags `name_match_signal = True` when one variable_id contains
         the other (case-insensitive) — for manual-review prioritization,
         not as independent evidence.

    This is a candidate sweep, not a verdict — every hit still needs a
    reviewer to read the real answer labels on both sides and confirm the
    mapping is a genuine semantic collapse (per Step 4i's directionality
    and coverage-gap rules) before reclassifying anything. Pair with
    `find_undispositioned_recode_hits()` to mechanically confirm every hit
    received an explicit disposition.

    Returns one row per confirmed-deterministic (A, B) pair with the
    finer-grained side (A), the collapsed side (B), match rate, support,
    qualifying/total group counts, and the naming-pattern signal.

    Performance note: this loops over the finer/"A" candidates only, and
    for each A tests every eligible B candidate in a single batched
    pandas groupby call (`.count()` / `.nunique()` over all B columns at
    once) instead of one groupby call per (A, B) pair. This is purely a
    performance change — same pre-filter, same determinism test, same
    output schema/row-set as a naive per-pair loop would produce — it
    exists because the per-pair-call overhead dominates runtime on
    datamaps with hundreds of eligible variables (hundreds of thousands
    of candidate pairs), not because the underlying test changed.
    """
    var_df = dm.drop_duplicates(subset=["variable_id"]).copy()
    # The collapsed/target side (B) must itself be a discrete, categorical-
    # like answer -- a "recode" collapses categories, so B is never numeric.
    # The finer/raw side (A) is NOT restricted the same way: the single most
    # common real-world recode pattern is a directly-asked `numeric` question
    # (e.g. raw age, raw income) bracketed into a hidden `ordinal`/
    # `categorical` variable -- excluding `numeric` from the A-side pool
    # would silently blind this scan to exactly that pattern (the real
    # `S1`-numeric -> `hAge`-ordinal pair that originally motivated this
    # function would not have been found otherwise).
    collapsed_types = {"categorical", "ordinal", "rating"}
    finer_types = collapsed_types | {"numeric"}
    ineligible_roles = {"excluded", "identifier"}
    role_ok = ~var_df["ddt_role"].astype(str).isin(ineligible_roles)
    finer_pool = var_df[var_df["ddt_type"].astype(str).isin(finer_types) & role_ok]
    collapsed_pool = var_df[var_df["ddt_type"].astype(str).isin(collapsed_types) & role_ok]
    finer_candidates = [v for v in finer_pool["variable_id"].tolist() if v in df.columns]
    collapsed_candidates = [v for v in collapsed_pool["variable_id"].tolist() if v in df.columns]

    # Cheap pre-filter: compute each variable's overall distinct-value count
    # once, so the batched per-A pass below only pays the determinism test
    # (step 2) on B columns that already pass the nunique(B) <= nunique(A)
    # and both-sides->=2-values conditions.
    nunique_overall = {
        v: df[v].nunique(dropna=True) for v in set(finer_candidates) | set(collapsed_candidates)
    }
    finer_candidates = [v for v in finer_candidates if nunique_overall[v] >= 2]
    collapsed_candidates = [v for v in collapsed_candidates if nunique_overall[v] >= 2]

    rows = []
    for a in finer_candidates:
        # Narrow B's to this A's eligible pool before the groupby, exactly as
        # the per-pair loop would have skipped these individually: B must be
        # a different variable and no finer-grained than A.
        b_cols = [
            b for b in collapsed_candidates
            if b != a and nunique_overall[b] <= nunique_overall[a]
        ]
        if not b_cols:
            continue

        sub = df.loc[df[a].notna(), [a] + b_cols]
        grouped = sub.groupby(a, observed=True)[b_cols]
        # One batched call each covers every B column for this A at once —
        # this is the step that collapses O(len(b_cols)) separate groupby
        # calls into O(1).
        counts = grouped.count()      # joint (A&B both non-null) support per group, per B
        nuniques = grouped.nunique()  # distinct non-null B values per group, per B

        active = counts > 0  # groups with >=1 jointly-answered row for this B
        qualifying = active & (counts >= min_group_support)
        n_joint = counts.sum(axis=0)
        n_groups_total = active.sum(axis=0)
        n_groups_qualifying = qualifying.sum(axis=0)
        n_qualifying_rows = counts.where(qualifying, 0).sum(axis=0)
        bad_qualifying_groups = (qualifying & (nuniques != 1)).sum(axis=0)

        is_hit = (
            (n_groups_qualifying > 0)
            & (bad_qualifying_groups == 0)
            & (n_joint >= min_joint_support)
        )
        if not is_hit.any():
            continue

        hit_b_cols = is_hit[is_hit].index.tolist()
        match_rate = (n_qualifying_rows[hit_b_cols] / n_joint[hit_b_cols]).fillna(0.0)
        a_lower = str(a).lower()
        for b in hit_b_cols:
            name_match_signal = a_lower in str(b).lower() or str(b).lower() in a_lower
            rows.append({
                "finer_variable": a,
                "collapsed_variable": b,
                "match_rate": round(float(match_rate[b]), 4),
                "n_joint_answered": int(n_joint[b]),
                "n_qualifying_rows": int(n_qualifying_rows[b]),
                "n_groups_qualifying": int(n_groups_qualifying[b]),
                "n_groups_total": int(n_groups_total[b]),
                "name_match_signal": name_match_signal,
            })
    out = pd.DataFrame(rows, columns=[
        "finer_variable", "collapsed_variable", "match_rate", "n_joint_answered",
        "n_qualifying_rows", "n_groups_qualifying", "n_groups_total", "name_match_signal",
    ])
    if out.empty:
        return out
    return out.sort_values(
        ["name_match_signal", "match_rate", "collapsed_variable"],
        ascending=[False, False, True],
    ).reset_index(drop=True)


def find_undispositioned_recode_hits(
    scan_result: pd.DataFrame,
    dm: pd.DataFrame,
    block_classification: Sequence[dict] | None = None,
) -> pd.DataFrame:
    """Reduce `scan_deterministic_recode_candidates()` output to one row per
    (finer_variable, collapsed_variable) pair that is still unresolved.

    A hit counts as already-resolved (and is excluded from the return) if
    EITHER of the following holds:
    1. The `collapsed_variable`'s own `reasoning` in `dm` contains a
       "Step 4i" disposition note (the required prefix convention — same
       convention as `find_undispositioned_plumbing_hits()`/
       `find_undispositioned_profiling_hits()` use for their respective
       steps) — whether that disposition confirmed the recode (and moved
       it to `ddt_role = reconstruct`) or explicitly rejected the pairing
       (e.g. a coincidental low-cardinality overlap, not a genuine
       semantic collapse).
    2. `block_classification` is supplied (e.g.
       `manifest['block_classification']`) and both variables in the pair
       already appear together in the same `recommendation:
       co_donation_unit` entry's `variables` list. A co-donation grouping
       already achieves Step 4i's goal (internal consistency between the
       two variables) via a different, equally valid mechanism — donating
       both from the same respondent record rather than algebraically
       reconstructing one from the other — so flagging it as a separate
       undispositioned recode gap would be a false positive. (Geography
       hierarchies are the common case: census-defined mappings like
       state -> division/region are deterministic by definition, but
       that determinism is a taxonomy fact, not evidence either side is a
       *derived* recode of the other.)

    This is the mandatory Step 4i completeness gate. An empty return does
    not mean every hit was correctly classified; it only confirms every
    hit was looked at and given an explicit, logged disposition, or is
    already covered by an existing co-donation grouping.
    """
    if scan_result.empty:
        return scan_result
    dedup = scan_result.drop_duplicates(subset=["finer_variable", "collapsed_variable"]).copy()
    reasoning_by_var = (
        dm.drop_duplicates(subset=["variable_id"])
        .set_index("variable_id")["reasoning"]
        .astype(str)
    )
    collapsed_reasoning = dedup["collapsed_variable"].map(reasoning_by_var).fillna("")
    has_disposition_note = collapsed_reasoning.str.contains("Step 4i", case=False, na=False)

    co_donation_sets = [
        set(entry.get("variables") or [])
        for entry in (block_classification or [])
        if entry.get("recommendation") == "co_donation_unit"
    ]

    def _already_co_donated(row: pd.Series) -> bool:
        pair = {row["finer_variable"], row["collapsed_variable"]}
        return any(pair <= block_vars for block_vars in co_donation_sets)

    already_co_donated = (
        dedup.apply(_already_co_donated, axis=1)
        if co_donation_sets
        else pd.Series(False, index=dedup.index)
    )
    return dedup.loc[~has_disposition_note & ~already_co_donated].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Step 4d: escape/DK-code detection
# ---------------------------------------------------------------------------

DEFAULT_ESCAPE_PATTERNS = (
    r"don'?t know",
    r"not applicable",
    r"\bn/?a\b",
    r"prefer not to",
    r"not sure",
    r"none of (?:the )?above",
    r"no opinion",
    r"too early to",
    r"not aware",
)


def scan_escape_codes(dm: pd.DataFrame, patterns: Sequence[str] | None = None) -> pd.DataFrame:
    """Find answer rows whose answer_label looks like a DK/NA/refused escape code.

    `patterns` defaults to a generic set of common English escape-code
    phrasings (Step 4d); pass a custom list to localize/extend without
    editing this function. Returns the matching rows of `dm` unchanged (for
    the analyst to decide dk_code/scale_exclude treatment per the skill).
    """
    pattern = "|".join(patterns or DEFAULT_ESCAPE_PATTERNS)
    labels = dm.get("answer_label", pd.Series(dtype=str)).astype(str)
    return dm[labels.str.contains(pattern, case=False, regex=True, na=False)]


def find_undispositioned_escape_hits(
    scan_result: pd.DataFrame,
    scale_exclude_col: str = "scale_exclude",
    reasoning_col: str = "reasoning",
) -> pd.DataFrame:
    """Reduce `scan_escape_codes()` output to rows still missing an explicit
    Step 4d disposition.

    `scan_escape_codes()` existed with no companion completeness check —
    unlike Step 4a/4b, nothing forced every escape-pattern-matching answer
    row to actually be marked `scale_exclude = TRUE` or explicitly
    confirmed as a genuine scale point (the "None - 0%" zero-anchor
    exception SKILL.md itself warns about). This closes that gap the same
    way: scope to the `ordinal`/`rating` variables Step 4d actually
    governs (`scale_exclude` has no meaning on other `ddt_type`s, so those
    rows are out of scope, not unresolved), then require either
    `scale_exclude == TRUE` (marked as an escape) or a `"Step 4d"`-prefixed
    `reasoning` note (explicitly confirmed a genuine scale point, not an
    escape, per the zero-anchor exception) before treating a hit as
    resolved.
    """
    if scan_result.empty:
        return scan_result
    in_scope = scan_result[
        scan_result.get("ddt_type", pd.Series(dtype=str)).astype(str).isin(["ordinal", "rating"])
    ].copy()
    if in_scope.empty:
        return in_scope
    dedup_subset = [c for c in ("variable_id", "answer_code") if c in in_scope.columns]
    if dedup_subset:
        in_scope = in_scope.drop_duplicates(subset=dedup_subset)
    scale_exclude = in_scope.get(scale_exclude_col, pd.Series(dtype=str)).astype(str).str.strip().str.upper()
    is_marked = scale_exclude.isin(["TRUE", "1", "1.0", "YES"])
    reasoning = in_scope.get(reasoning_col, pd.Series(dtype=str)).astype(str)
    has_disposition_note = reasoning.str.contains("Step 4d", case=False, na=False)
    resolved = is_marked | has_disposition_note
    return in_scope.loc[~resolved].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Spec text helpers (Step 4e/4h derivation-formula discovery)
# ---------------------------------------------------------------------------


def find_derivation_passages(spec_text: str, variable_name: str, context_chars: int = 400) -> list[str]:
    """Thin re-export of `tango.prep.spec_index.find_derivation_passages`.

    Kept as a module-level name here (rather than only importing it) so
    existing per-project analysis scripts that call
    `ddt_review_toolkit.find_derivation_passages(...)` continue to work
    unchanged. See `index_spec_derivations`/`scan_label_derivation_candidates`
    below for the Step 0 batch versions (idea #2: index the whole spec once,
    upfront, instead of searching it on demand per variable).
    """
    return _find_derivation_passages(spec_text, variable_name, context_chars=context_chars)


def index_spec_derivations(
    spec_text: str, variable_ids: Sequence[str], context_chars: int = 400
) -> dict[str, list[str]]:
    """Convenience wrapper around `tango.prep.spec_index.build_spec_index`.

    Run once at Step 0 over every variable in the datamap, producing a
    `{variable_id: [passages]}` lookup reused for the rest of the run
    instead of re-searching `spec_text` from scratch per variable per step.
    An empty list for a variable means "no passage matched this exact
    name" -- not "confirmed absent from the spec" (see docstring on
    `build_spec_index` for why).
    """
    return build_spec_index(spec_text, variable_ids, context_chars=context_chars)


def scan_label_derivation_candidates(datamap: pd.DataFrame, **kwargs: Any) -> pd.DataFrame:
    """Convenience wrapper around `tango.prep.spec_index.scan_self_documenting_labels`.

    Vectorized Step 0 "self-documenting label scan" (derivation phrasing,
    routing-gate conditions, pipe-dependency markers) across the whole
    datamap's label columns in one pass. A candidate source only -- every
    hit still needs the same data-validation crosstab before being recorded.
    """
    return scan_self_documenting_labels(datamap, **kwargs)


# ---------------------------------------------------------------------------
# Step 10: precursor-variable search (mandatory for
# gate_confirmed_mechanism_unconfirmed gates)
# ---------------------------------------------------------------------------


def run_precursor_scan(
    df: pd.DataFrame,
    gate_col: str,
    candidates: Sequence[str] | None = None,
    datamap: pd.DataFrame | None = None,
    ledger: "EvidenceLedger | None" = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Run the full Step 10 precursor-variable search for one gate and return
    both the scan table and the ready-to-paste evidence record in one call.

    If `candidates` is not supplied and `datamap` is, candidates are
    generated with `suggest_precursor_candidates` (same-stem / adjacent-row
    heuristic) -- review that list before trusting it exhaustively; it is a
    starting point, not a substitute for adding other plausible candidates
    (e.g. from a spec/label scan) by hand.

    Returns
    -------
    dict with keys:
      - "scan": the full `scan_precursor_candidates` DataFrame
      - "evidence_record": the formatted text for `mechanism_confidence_note`
      - "classification": the best candidate's classification
      - "best_candidate": the best candidate's column name (or None)
    """
    if candidates is None:
        if datamap is None:
            raise ValueError("supply either candidates or datamap (to auto-suggest)")
        candidates = suggest_precursor_candidates(datamap, gate_col)

    scan = scan_precursor_candidates(df, gate_col, candidates, **kwargs)
    evidence_record = format_precursor_evidence_record(scan, gate_col, candidates_tested=candidates)

    best_candidate = None
    classification = "no_precursor_found"
    if not scan.empty:
        best_candidate = scan.iloc[0]["candidate"]
        classification = scan.iloc[0]["classification"]

    if ledger is not None:
        ledger.log(
            "precursor_scan",
            gate_col,
            evidence_record,
            classification=classification,
            best_candidate=best_candidate,
        )

    return {
        "scan": scan,
        "evidence_record": evidence_record,
        "classification": classification,
        "best_candidate": best_candidate,
    }


def find_variables_needing_gate_role_check(
    dm: pd.DataFrame,
    manifest: Mapping[str, Any],
) -> list[str]:
    """Mechanically derive the Step 4g required-keys list instead of
    hand-typing it into `ledger_required_keys={'gate_role': [...]}`.

    Per Step 4g's positive-verification-test rule, every `reconstruct`
    variable that appears as a `source_variable` in any `derived_gates`
    manifest entry must have a `run_gate_role_check()` evidence record.
    Hand-assembling that list each run risks silently omitting a variable
    — the same shape of gap `find_undispositioned_plumbing_hits()` closed
    for Step 4a (nothing forces the full set to be enumerated before
    checking it against the ledger). This derives the required set
    directly from the already-built `manifest` and the current `dm`
    instead, so it can be passed straight into
    `run_completion_audit(..., ledger_required_keys={'gate_role': find_variables_needing_gate_role_check(dm, manifest)})`.

    Returns a sorted list of `variable_id`s with `ddt_role == 'reconstruct'`
    that appear in at least one `derived_gates` entry's `source_variables`
    list. Does not itself check whether the record exists or passed —
    that's `run_completion_audit`'s evidence-ledger-completeness check (#6).
    """
    reconstruct_ids = set(
        dm.loc[dm["ddt_role"].astype(str) == "reconstruct", "variable_id"].astype(str)
    )
    needed: set[str] = set()
    for entry in manifest.get("derived_gates", []):
        sources = entry.get("source_variables") or []
        if isinstance(sources, str):
            sources = [sources]
        for s in sources:
            if str(s) in reconstruct_ids:
                needed.add(str(s))
    return sorted(needed)


def run_gate_role_check(
    df: pd.DataFrame,
    var_col: str,
    downstream_cols: Sequence[str],
    ledger: "EvidenceLedger | None" = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Run the Step 4g two-part gate-role test for one variable and return
    both the raw result and the ready-to-paste `gate_role_note` text.

    Logs to `ledger` under category `"gate_role"` with key `var_col` when
    a ledger is supplied, so the record can be retrieved later (or its
    absence caught by `ledger.missing(...)`) instead of being retyped.
    """
    result = evaluate_gate_role(df, var_col, downstream_cols, **kwargs)
    evidence_record = render_gate_role_evidence(result)

    if ledger is not None:
        ledger.log(
            "gate_role",
            var_col,
            evidence_record,
            assignment=result["assignment"],
        )

    return {**result, "evidence_record": evidence_record}


def run_reconstruction_check(
    key: str,
    plain_english: str,
    expression: str,
    test_cases: Sequence[tuple[Mapping[str, Any], Any]],
    sources: Sequence[str],
    ledger: "EvidenceLedger | None" = None,
) -> dict[str, Any]:
    """Actually evaluate a reconstruction rule against sample rows and
    return both the raw result and the ready-to-paste `reconstruction_rule`
    preamble text.

    `key` identifies the variable this rule is for (used as the ledger
    key). Logs to `ledger` under category `"reconstruction_rule"` when
    supplied. A failing self-test is still logged -- `ledger.missing`
    only tells you a record is absent, not that every logged record
    passed; check `result["all_passed"]` (or filter
    `ledger.to_dataframe()`) to find rules that failed their self-test.
    """
    result = run_reconstruction_self_test(expression, test_cases)
    evidence_record = render_reconstruction_evidence(plain_english, result, sources)

    if ledger is not None:
        ledger.log(
            "reconstruction_rule",
            key,
            evidence_record,
            all_passed=result["all_passed"],
        )

    return {**result, "evidence_record": evidence_record}


def run_identity_tier3_scan(
    loop_key: str,
    df: pd.DataFrame,
    loop_cols: Sequence[str],
    candidates: Sequence[str],
    tier1_result: str,
    tier2_result: str,
    valid_codes: Sequence[Any] | None = None,
    ledger: "EvidenceLedger | None" = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Run the Tier-3 data-only scan for one loop's identity-variable
    resolution and assemble the full three-tier evidence record.

    Tier 1/2 results are still supplied by the caller (they require
    reading the spec/instrument, which this module does not do) -- only
    Tier 3's null-pattern/value-set check is mechanized. Step 3 of the
    procedure (cross-slot value-matching confirmation) still requires
    manual review; see `identity_scan.py`'s module docstring.

    Logs to `ledger` under category `"identity_variable"` with key
    `loop_key` when a ledger is supplied.
    """
    scan = scan_identity_candidates(df, loop_cols, candidates, valid_codes=valid_codes, **kwargs)
    evidence_record = render_identity_evidence(
        tier1_result, tier2_result, tier3_scan=scan, candidates_tested=candidates
    )

    best_candidate = None
    if not scan.empty and scan.iloc[0]["classification"] == "tier3_candidate":
        best_candidate = scan.iloc[0]["candidate"]

    if ledger is not None:
        ledger.log(
            "identity_variable",
            loop_key,
            evidence_record,
            best_candidate=best_candidate,
        )

    return {
        "scan": scan,
        "evidence_record": evidence_record,
        "best_candidate": best_candidate,
    }


# ---------------------------------------------------------------------------
# Speedup idea #3: component-based work partitioning (see partition.py
# docstring for the correctness caveats before relying on this for an
# actual parallel sub-agent run)
# ---------------------------------------------------------------------------


def partition_review_work(
    n_shards: int,
    all_variable_ids: Sequence[str],
    value_gate_rows: pd.DataFrame | None = None,
    block_conflict_rows: pd.DataFrame | None = None,
    type5a_rows: pd.DataFrame | None = None,
    spec_index: dict[str, list[str]] | None = None,
    extra_edges: Iterable[tuple[str, str]] | None = None,
) -> list[list[set[str]]]:
    """Build the candidate-relationship graph from every available source and
    assign whole connected components to `n_shards` workers.

    Convenience wrapper combining `build_candidate_edges`,
    `partition_into_independent_components`, and
    `assign_components_to_shards` in one call. A mandatory global merge/
    reconciliation pass (re-running the hub-fanout check on the combined
    shard output) is still required after shards complete, before Step 7 --
    this function only produces the work assignment, it does not replace
    that pass.
    """
    edges = build_candidate_edges(
        value_gate_rows=value_gate_rows,
        block_conflict_rows=block_conflict_rows,
        type5a_rows=type5a_rows,
        spec_index=spec_index,
        spec_index_variable_ids=all_variable_ids if spec_index is not None else None,
        extra_edges=extra_edges,
    )
    components = partition_into_independent_components(edges, nodes=all_variable_ids)
    return assign_components_to_shards(components, n_shards)


# ---------------------------------------------------------------------------
# Step 9/10: validation, save, and manifest assembly
# ---------------------------------------------------------------------------

STANDARD_DATAMAP_COLUMNS = [
    "question_group",
    "question_id",
    "question_type",
    "variable_id",
    "question_title",
    "variable_label",
    "answer_code",
    "answer_label",
    "scale_exclude",
    "dk_code",
    "ddt_type",
    "ddt_role",
    "gate_role",
    "reconstruction_rule",
    "reasoning",
    "flagged_for_review",
    "flagged_review_note",
]

VALID_DDT_TYPES = {
    "numeric",
    "ordinal",
    "categorical",
    "binary",
    "rating",
    "multi_select",
    "ranking",
    "text",
    "datetime",
}


_NOT_RECOVERABLE_PHRASES = ("not fully recoverable", "only partially recoverable")


def validate_reconstruction_rule_format(text: str, variable_id: str) -> None:
    """Confirm one `reconstruction_rule` string will actually be parsed by
    ATHENA's manifest-consuming engine (confirmed against the literal
    `_extract_recon_rule` parser in ATHENA_package_v2_0_10's `athena_core.py`)
    instead of silently falling back to a 100%-null variable in synthetic
    output.

    Mirrors ATHENA's own extraction exactly:
      1. Finds the literal `Python:` tag -- rules using any other wording or
         format (e.g. a prose description of the derivation with no tag) are
         exactly what ATHENA's engine treats as unrecoverable and nulls out.
      2. Extracts the text between `Python:` and the next `) Sources:` /
         `. Sources:` marker (ATHENA's own termination heuristic).
      3. Confirms that extracted text actually `compile()`s as a Python
         expression -- a plain-English description after the `Python:` tag
         (e.g. "X = lookup(Y) where Y in {...} -> 1 (label), ... i.e. X
         equals ...") is not valid Python and will raise at reconstruction
         time in ATHENA, not merely read as a no-op.

    Also requires the `Plain English:` lead-in and a `Sources:` close, since
    SKILL.md mandates the full three-part tagged structure (ATHENA's parser
    only strictly requires the `Python:` tag and an end marker, but the skill
    requires more so every rule is self-documenting).

    Raises ValueError with the specific violation if any check fails. Skips
    rules containing the documented "not fully recoverable" / "only
    partially recoverable" escape phrases -- those are intentionally left
    unparsed (ATHENA writes the variable as null by design in that case).
    """
    raw = str(text).strip()
    if not raw:
        raise ValueError(
            f"'{variable_id}': ddt_role=reconstruct but reconstruction_rule is empty. "
            "Every reconstruct variable needs either a tagged rule or an explicit "
            "'not fully recoverable' / 'only partially recoverable' note."
        )
    if any(p in raw for p in _NOT_RECOVERABLE_PHRASES):
        return  # intentionally unrecoverable -- ATHENA nulls this by design

    if "Plain English:" not in raw:
        raise ValueError(
            f"'{variable_id}': reconstruction_rule is missing the required "
            "'Plain English:' lead-in. Required format: "
            "'Plain English: <description>. Python: <expr>. Sources: <cols>.'"
        )

    py_start = raw.find("Python:")
    if py_start < 0:
        raise ValueError(
            f"'{variable_id}': reconstruction_rule has no literal 'Python:' tag. "
            "ATHENA's rule extractor (athena_core.py, _extract_recon_rule) looks "
            "for this exact tag and will silently write this variable as 100% "
            "null in synthetic output if it is missing -- a prose description "
            "alone is not enough, even if it fully explains the derivation."
        )

    expr_raw = raw[py_start + len("Python:"):]
    end = re.search(r"\)\s*\.?\s*Sources?\s*:", expr_raw)
    if end:
        expr = expr_raw[: end.start() + 1].strip().rstrip(".")
    else:
        end2 = re.search(r"\.\s*Sources?\s*:", expr_raw)
        if end2:
            expr = expr_raw[: end2.start()].strip().rstrip(".")
        else:
            raise ValueError(
                f"'{variable_id}': reconstruction_rule has a 'Python:' tag but no "
                "'Sources:' close marker. ATHENA's parser would consume the "
                "entire remainder of the string as the expression -- required "
                "format: 'Plain English: <description>. Python: <expr>. "
                "Sources: <cols>.'"
            )

    if not expr:
        raise ValueError(f"'{variable_id}': reconstruction_rule's 'Python:' tag has no expression before 'Sources:'.")

    try:
        compile(expr, "<reconstruction_rule>", "eval")
    except SyntaxError as exc:
        raise ValueError(
            f"'{variable_id}': reconstruction_rule's Python expression does not "
            f"compile -- this is prose, not an evaluable expression, and ATHENA "
            f"will raise/null this variable at reconstruction time. "
            f"Extracted text: {expr!r}. SyntaxError: {exc}"
        ) from exc


def validate_derived_gates_schema(derived_gates: Sequence[Mapping[str, Any]]) -> None:
    """Confirm every `derived_gates` manifest entry uses the exact keys
    ATHENA_package_v2_0_10's `athena_core.py` literally reads
    (`dg.get('source_variables', [])` / `dg.get('gated_variables', [])`),
    matching SKILL.md's documented Step 10 schema.

    A `derived_gates` entry using different key names (e.g. `variable` /
    `controls` instead of `source_variables` / `gated_variables`) is not an
    error ATHENA surfaces loudly -- it is silently treated as an empty/no-op
    entry, meaning the value-based off-path null guard and the donor
    gate-consistency constraint (Change 7) never fire for that gate at all.
    Catch this at manifest-build time instead of discovering it as a
    synthetic-data correctness gap downstream.

    Raises ValueError listing every entry missing a required key.
    """
    required = ("gate_id", "source_variables", "gated_variables", "gate_type",
                "reconstruction_rule", "mechanism_confidence", "mechanism_confidence_note")
    problems = []
    for i, dg in enumerate(derived_gates):
        missing = [k for k in required if k not in dg]
        if missing:
            label = dg.get("gate_id") or dg.get("source_variables") or f"entry #{i}"
            problems.append(f"{label}: missing key(s) {missing}")
        elif not dg.get("source_variables") or not dg.get("gated_variables"):
            label = dg.get("gate_id", f"entry #{i}")
            problems.append(f"{label}: 'source_variables' and/or 'gated_variables' is empty")
    if problems:
        raise ValueError(
            "derived_gates entries do not match the schema ATHENA's engine reads "
            "(source_variables / gated_variables, not any other key names):\n  "
            + "\n  ".join(problems)
        )


def validate_loop_instances_format(loop_instances: Sequence[Mapping[str, Any]]) -> None:
    """Confirm every `loop_instances` manifest entry is complete enough for
    ATHENA_package_v2_0_10's Change 8C cross-slot identity/duplicate check to
    actually activate, instead of silently no-op'ing.

    Ground-truthed against the literal consumption code in `athena_core.py`:
    Change 8C's block-identity map is only built for a loop entry when
    `loop.get('requires_identity_matching')` is truthy -- a missing or false
    value causes the engine to skip that entry entirely, with no warning. An
    entry that documents an `identity_variable` and describes identity
    matching in its `note` field, but never sets
    `requires_identity_matching: true` or never populates `instances`,
    produces a dormant entry: Change 8C runs, finds nothing to check, and the
    project's own QA report shows `cross_slot_dup_violations: 0` --
    indistinguishable from a loop that was actually checked and passed.

    Enforces:
      1. Every entry has an explicit `requires_identity_matching` key
         (`True` or `False`) -- never omitted. Declaring intent explicitly
         is required even when the answer is "not needed."
      2. If `requires_identity_matching` is `True`, or `identity_variable`
         is populated (non-null/non-empty), `instances` must be a non-empty
         list.
      3. Every item in `instances` has both `id` and `slot` keys populated
         (not just present with falsy/empty values; `slot: 0` is allowed).

    Raises ValueError listing every entry that fails, identified by `stem`.
    """
    problems: list[str] = []
    for i, loop in enumerate(loop_instances):
        label = loop.get("stem") or f"entry #{i}"
        if "requires_identity_matching" not in loop:
            problems.append(
                f"{label}: missing 'requires_identity_matching' key -- must be "
                "explicitly true or false, never omitted"
            )
            continue
        requires_identity = bool(loop.get("requires_identity_matching"))
        has_identity_var = bool(loop.get("identity_variable"))
        instances = loop.get("instances") or []
        if (requires_identity or has_identity_var) and not instances:
            problems.append(
                f"{label}: requires_identity_matching={requires_identity!r} and/or "
                f"identity_variable={loop.get('identity_variable')!r} set, but "
                "'instances' is empty -- Change 8C will find nothing to check and "
                "silently report zero violations instead of actually validating"
            )
            continue
        if requires_identity or has_identity_var:
            for j, inst in enumerate(instances):
                missing = [k for k in ("id", "slot") if inst.get(k) != 0 and not inst.get(k)]
                if missing:
                    problems.append(f"{label}: instances[{j}] missing/empty key(s) {missing}")
    if problems:
        raise ValueError(
            "loop_instances entries are incomplete for ATHENA's Change 8C "
            "cross-slot identity/duplicate check to activate:\n  "
            + "\n  ".join(problems)
        )


# The six markers of the Step 4g "Mandatory evidence record" structured
# format (SKILL.md): a `mechanism_confidence_note` is only treated as
# complete when all six are present. "Precursor scan completed." is the
# fixed opening statement; the remaining five are the actual evidence
# fields. A narrative-only note (e.g. "spec doesn't name a mechanism")
# fails this check even if it is long and well-written.
_MECHANISM_EVIDENCE_MARKERS = (
    "Precursor scan completed",
    "Candidates tested",
    "Null-pattern accuracy",
    "Value-direction accuracy",
    "Classification",
    "Action taken",
)


def find_incomplete_mechanism_evidence_hits(
    derived_gates: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Mechanize Step 4g's "Self-check before proceeding" (SKILL.md), which
    was previously pure prose: "count every `derived_gate` entry ... that
    has `mechanism_confidence: gate_confirmed_mechanism_unconfirmed` ...
    verify its `mechanism_confidence_note` contains the structured evidence
    record ... If any entry is missing the record, stop and complete it
    now. This is a hard gate -- not a suggestion." A self-graded prose
    check with no backing function is the exact gap this toolkit's other
    `find_undispositioned_*_hits()` helpers were built to close elsewhere
    in Step 4 -- this closes the same gap for Step 4g.

    For every `derived_gates` entry whose `mechanism_confidence` is
    `gate_confirmed_mechanism_unconfirmed`, checks that
    `mechanism_confidence_note` contains all six required markers of the
    structured evidence record (see `_MECHANISM_EVIDENCE_MARKERS`).

    Returns a list of dicts (one per incomplete entry) with `gate_id`,
    `missing_fields`, and the offending `mechanism_confidence_note` -- empty
    list means every unconfirmed-mechanism gate has a complete record.
    """
    hits: list[dict[str, Any]] = []
    for i, dg in enumerate(derived_gates or []):
        if dg.get("mechanism_confidence") != "gate_confirmed_mechanism_unconfirmed":
            continue
        note = str(dg.get("mechanism_confidence_note") or "")
        missing = [marker for marker in _MECHANISM_EVIDENCE_MARKERS if marker not in note]
        if missing:
            hits.append({
                "gate_id": dg.get("gate_id", f"entry #{i}"),
                "missing_fields": missing,
                "mechanism_confidence_note": note,
            })
    return hits


_AFFECTED_BLOCKS_RE = re.compile(r"Affected blocks:\s*(.+?)(?:\.\s*Recommendation|\.\s*$|\n|$)")


def find_inconsistent_co_donation_blocks(
    block_classification: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Mechanize Step 6's "Self-check before proceeding to Step 7"
    (SKILL.md), which was previously pure prose: "for every
    `conflict_type: 5a` or `conflict_type: 5b` entry, verify that every
    other block named in its `evidence` field also has `recommendation:
    co_donation_unit`. If any affected block is missing this, stop and add
    it. This is a hard gate." Like the Step 4g self-check above, this had
    no backing function -- ATHENA's `_build_blocks()` only treats a 5a/5b
    relationship as indivisible when co_donation_unit is set on every
    affected block's own entry, so a classification that is correct but
    only applied to the downstream block silently fails to enforce
    anything at donation time.

    Parses the `evidence` field's structured "Affected blocks: [...]" list
    (per the Step 6 mandatory evidence-record format) for every
    `conflict_type in {"5a", "5b"}` entry, and checks that every other
    block named there has its own `block_classification` entry with
    `recommendation == "co_donation_unit"`.

    Returns a list of dicts (one per problem entry) identifying either a
    missing/unparseable "Affected blocks:" list, or the specific affected
    block_ids still missing `co_donation_unit` -- empty list means every
    5a/5b relationship is consistently enforced across all its blocks.
    """
    by_block_id: dict[str, list[Mapping[str, Any]]] = {}
    for entry in block_classification or []:
        bid = entry.get("block_id")
        if bid is not None:
            by_block_id.setdefault(str(bid), []).append(entry)

    hits: list[dict[str, Any]] = []
    for entry in block_classification or []:
        if entry.get("conflict_type") not in ("5a", "5b"):
            continue
        block_id = entry.get("block_id")
        evidence = str(entry.get("evidence") or "")
        match = _AFFECTED_BLOCKS_RE.search(evidence)
        if not match:
            hits.append({
                "block_id": block_id,
                "conflict_type": entry.get("conflict_type"),
                "issue": (
                    "evidence field has no parseable 'Affected blocks: [...]' list "
                    "-- cannot verify co_donation_unit was applied to every block in "
                    "this 5a/5b relationship"
                ),
            })
            continue
        affected_ids = [
            token.strip().strip("[]").strip()
            for token in re.split(r"[,\n]", match.group(1))
            if token.strip().strip("[]").strip()
        ]
        missing_co_donation = [
            aid for aid in affected_ids
            if aid != str(block_id)
            and not any(
                e.get("recommendation") == "co_donation_unit"
                for e in by_block_id.get(aid, [])
            )
        ]
        if missing_co_donation:
            hits.append({
                "block_id": block_id,
                "conflict_type": entry.get("conflict_type"),
                "missing_co_donation_unit_on": missing_co_donation,
            })
    return hits


def find_undispositioned_loop_co_donation_hits(
    loop_instances: Sequence[Mapping[str, Any]],
    block_classification: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Mechanize Step 6 item 0's completeness self-check (v3.22): confirm
    every content-is-identity loop -- *either* subtype, trigger (a) the
    indexed-lookup case or trigger (b) the parallel-attribute-family case
    -- has an explicit, citable `co_donation_unit` disposition, rather than
    silently reaching Step 13 undispositioned or only implicitly covered.

    This deliberately does not try to distinguish trigger (a) from trigger
    (b): both subtypes legitimately share `loop_type: "content_is_identity"`
    and both leave `loop_instances.instances` empty (there is no separate
    per-slot identity record for either -- that is the defining property of
    this loop category), so there is no reliable manifest-only signal to
    tell them apart. Treating them uniformly also closes a false-positive
    risk an earlier draft of this function had: if only the parallel-
    attribute-family subtype (trigger b) were checked, a correctly-handled
    indexed-lookup loop (trigger a) that happened to also set `loop_type:
    "content_is_identity"` (an accurate label for it too -- Step 5's own
    text calls the indexed-lookup MaxDiff example a "canonical case" of
    content-is-identity) would have no way to be distinguished from a loop
    that was never dispositioned at all, and could be wrongly flagged.
    Requiring both triggers' `block_classification` entries to cite the
    loop's `loop_id`/`stem` in `evidence` (now documented in Step 6 item 0
    for both (a) and (b)) avoids that false positive without needing to
    tell the subtypes apart.

    Before this function existed, Step 6 item 0's only trigger was the
    indexed-lookup subtype (trigger a) -- a loop with
    `requires_identity_matching: False` and no indexed-lookup dependency
    (trigger b) could reach Step 13 with every attribute family still
    donated from its own independent `question_group` block, silently
    allowing ATHENA to synthesize attribute combinations the survey's own
    design logic forbids.

    (Motivating incident: `Brand_Val_10_14_2026`'s `DCM1_tasks` loop
    (`loop_type: "content_is_identity"`, `requires_identity_matching:
    False`) covers five parallel attribute families -- `hBrand_N`,
    `hPAID_N`, `hROLE_N`, `hINVESTMENT_N`, `hSERVICED_N` -- with no
    indexed-lookup `reconstruction_rule` anywhere in the datamap, so
    `detect_indexed_reconstruction_dependencies()` correctly returns
    nothing for it. The project's own Step 4f evidence already contained
    the spec citation "IF BRAND=INDEPENDENT FINANCIAL ADVISOR THEN ROLE OF
    FINANCIAL ADVISOR CANNOT BE NO FINANCIAL ADVISOR", proving independent
    per-family donation could synthesize a card the real instrument could
    never have shown, yet the manifest's `block_classification` had zero
    entries covering this battery -- the gap this function now catches.)

    A `loop_instances` entry is in scope when `requires_identity_matching`
    is `False` and `loop_type == "content_is_identity"` -- callers should
    set `loop_type` for this category (Step 5, both subtypes) specifically
    so this function (and a human skimming the manifest) can distinguish
    it from an ordinary fixed battery or a vendor-style identity loop.
    Entries without `loop_type` set are not flagged here (there is no
    reliable way to tell a content-is-identity loop from any other loop
    shape without that label) -- this is a known, accepted scope limit,
    not a guarantee of exhaustiveness independent of that field being set.

    For every in-scope entry, this looks for at least one
    `block_classification` entry with `recommendation == "co_donation_unit"`
    whose `evidence` field cites the loop's `loop_id` (or `stem`, for
    entries using the base schema's field name) as a literal substring --
    a deliberately simple citation requirement (not a variable-list
    resolver, since `instances` is legitimately empty for this category)
    that forces an explicit, auditable disposition rather than an implicit
    one.

    (v3.22 addition) If the loop's entry also sets `response_variables`
    (a list of stems naming the loop's own pick/rating/allocation
    variable(s) -- see Step 5's "the loop's own response variable" note,
    e.g. `["DCM1_N"]` for a DCM forced-choice pick, or two stems for a
    MaxDiff best/worst pair) this additionally requires every listed stem
    to appear as a literal substring somewhere in that same pool of
    `co_donation_unit` evidence strings (not necessarily the same entry as
    the `loop_id` citation). This stays at the same citation-only rigor as
    the `loop_id` check above -- it does not resolve or validate the
    `variables` field of any `block_classification` entry -- so a loop
    citing its `loop_id` but never mentioning its declared response
    variable(s) is still caught, closing the gap found in
    `Brand_Val_10_14_2026`'s `DCM1_tasks` loop: the loop_id was eligible to
    be cited while `DCM1_N` (the pick variable paired with each task's
    five attribute families) was never required to join the same
    donation unit at all. Loops that omit `response_variables` (or set it
    to an empty list) are unaffected -- this sub-check simply has nothing
    to verify for them, the same accepted scope limit as `loop_type` not
    being schema-enforced.

    Returns a list of dicts (one per undispositioned loop) with `loop_id`,
    `note`, and `missing` (a list naming what was not found -- `"loop_id"`
    and/or one entry per uncited `response_variables` stem) -- empty list
    means every content-is-identity loop (either subtype) has at least one
    cited `co_donation_unit` grouping, with every declared response
    variable also cited.
    """
    cited_evidence = [
        str(entry.get("evidence") or "")
        for entry in (block_classification or [])
        if entry.get("recommendation") == "co_donation_unit"
    ]

    hits: list[dict[str, Any]] = []
    for loop in loop_instances or []:
        if loop.get("requires_identity_matching") is not False:
            continue
        if loop.get("loop_type") != "content_is_identity":
            continue
        loop_id = str(loop.get("loop_id") or loop.get("stem") or "")
        if not loop_id:
            continue
        missing: list[str] = []
        if not any(loop_id in evidence for evidence in cited_evidence):
            missing.append("loop_id")
        response_variables = loop.get("response_variables") or []
        for stem in response_variables:
            stem_str = str(stem)
            if not any(stem_str in evidence for evidence in cited_evidence):
                missing.append(f"response_variable:{stem_str}")
        if missing:
            hits.append(
                {"loop_id": loop_id, "note": loop.get("note", ""), "missing": missing}
            )
    return hits


def find_blank_question_group_rows(dm: pd.DataFrame) -> pd.DataFrame:
    """Mechanize Step 7a's "Baseline default only" rule, previously pure
    prose with no completeness check: "for every variable, if
    `question_group` is blank, set it to that variable's own `question_id`.
    This guarantees the column is never blank." Nothing previously verified
    this was actually done for every row before Step 9.

    Returns the subset of `dm` where `question_group` is still null/blank
    (empty after stripping whitespace) -- empty DataFrame means the
    baseline default has been applied everywhere.
    """
    if "question_group" not in dm.columns:
        return dm.iloc[0:0]
    blank_mask = dm["question_group"].isna() | dm["question_group"].astype(str).str.strip().eq("")
    return dm[blank_mask]


def find_unflagged_missing_notes(dm: pd.DataFrame) -> pd.DataFrame:
    """Mechanize Step 8's "`flagged_review_note` required whenever
    `flagged_for_review == TRUE`" rule (Datamap schema table), previously
    pure prose with no completeness check.

    Returns the subset of `dm` where `flagged_for_review` is truthy
    (`True`, `"TRUE"`, `"True"`, `1`) but `flagged_review_note` is
    null/blank -- empty DataFrame means every flagged row has a note.
    """
    if "flagged_for_review" not in dm.columns:
        return dm.iloc[0:0]
    flagged_mask = dm["flagged_for_review"].astype(str).str.strip().str.upper().eq("TRUE") | (
        dm["flagged_for_review"] == True  # noqa: E712 -- also catch real booleans/1
    )
    if "flagged_review_note" not in dm.columns:
        return dm[flagged_mask]
    blank_note_mask = (
        dm["flagged_review_note"].isna()
        | dm["flagged_review_note"].astype(str).str.strip().eq("")
    )
    return dm[flagged_mask & blank_note_mask]


# Step 11's ten required summary sections, matched case-insensitively as a
# substring against the header text SKILL.md itself uses for each one. A
# report can phrase the surrounding prose however it likes; what's required
# is that the named heading actually appears (even over an explicitly-empty
# section), not that a number or list happens to be present somewhere.
_STEP11_REQUIRED_SECTIONS = [
    "Type changes",
    "Role changes",
    "Scale exclusions",
    "Question groups",
    "Routing/gate findings",
    "Parallel loops",
    "Block conflicts",
    "Flagged rows",
    "Final distribution",
    "Spec availability",
]

# Step 12's five required named subsections (12a-12e). Both the label and a
# keyword from its title are required so a stray "12a" elsewhere in the text
# (e.g. a variable ID or row count) cannot satisfy the check.
_STEP12_REQUIRED_SUBSECTIONS = [
    ("12a", "type borderline"),
    ("12b", "role judgment"),
    ("12c", "excluded variable"),
    ("12d", "data quality"),
    ("12e", "block-conflict"),
]


def find_missing_step11_sections(report_text: str) -> list[str]:
    """Mechanize Step 11's "Summarize" section list, previously pure prose
    with no completeness check: ten named sections (Type changes through
    Spec availability) are each required to appear in the write-up, even
    when a section's content is empty -- "skip a category only if it is
    genuinely empty, state that explicitly rather than omitting the
    heading" is Step 12's rule but the same standard is implied for Step 11
    by "If this section is empty, explicitly state..." under Scale
    exclusions specifically. Nothing previously verified all ten headings
    were actually present in the drafted report before Step 13 was treated
    as done.

    Returns the list of required section names with no case-insensitive
    substring match anywhere in `report_text` -- empty list means every
    required heading is present.
    """
    text_lower = report_text.lower()
    return [name for name in _STEP11_REQUIRED_SECTIONS if name.lower() not in text_lower]


def find_missing_step12_subsections(report_text: str) -> list[str]:
    """Mechanize Step 12's "Human review guidance" subsection list,
    previously pure prose with no completeness check: five named
    subsections (12a-12e) are each required to appear, even when a
    category is genuinely empty ("skip a category only if it is genuinely
    empty -- state that explicitly rather than omitting the heading").
    Nothing previously verified all five were actually present in the
    drafted report before Step 13 was treated as done.

    Returns the list of required subsection labels (e.g. `"12a"`) for which
    either the label or its title keyword is missing (case-insensitive)
    from `report_text` -- empty list means every required subsection is
    present under its proper heading.
    """
    text_lower = report_text.lower()
    missing = []
    for label, keyword in _STEP12_REQUIRED_SUBSECTIONS:
        if label.lower() not in text_lower or keyword.lower() not in text_lower:
            missing.append(label)
    return missing


# Matches an f-string dynamic/indexed column lookup inside a reconstruction_rule,
# e.g. `row.get(f"hItem{int(row.get('Q50_1c1'))}_1")`. Captures the literal prefix
# before the brace, the inner index variable name, and the literal suffix after
# the brace, regardless of what wraps the inner `row.get(...)` call (`int(...)`,
# nothing, etc.) or which quote character the outer f-string uses.
_DYNAMIC_LOOKUP_RE = re.compile(
    r"f(?P<q>['\"])(?P<prefix>[^{}'\"]*)\{[^{}]*row\.get\(\s*"
    r"(?P<iq>['\"])(?P<index_var>[^'\"]+)(?P=iq)\s*\)[^{}]*\}"
    r"(?P<suffix>[^'\"]*)(?P=q)"
)


def detect_indexed_reconstruction_dependencies(datamap: pd.DataFrame) -> list[dict[str, Any]]:
    """Mechanically find dynamic/indexed column-family dependencies hidden in
    `reconstruction_rule` text, instead of relying on manually recognizing the
    pattern in each `reconstruct` row by hand.

    This is the detection signature for content-is-identity loops (see Step 5):
    a `reconstruct` rule whose `Python:` expression contains an f-string lookup
    like `row.get(f"hItem{int(row.get('Q50_1c1'))}_1")` is proof that (a) an
    *index variable* (`Q50_1c1`) and (b) an *indexed column family*
    (`hItem1_1`, `hItem2_1`, `hItem3_1`, `hItem4_1`, matched by the
    `hItem\\d+_1` pattern reconstructed from the literal prefix/suffix around
    the brace) must be donated from the same donor -- otherwise the
    reconstructed value pairs content and index from two unrelated donors.
    This is a `block_classification` / `recommendation: co_donation_unit`
    finding, not a role change: the indexed family's own `ddt_role` is left
    untouched.

    Parameters
    ----------
    datamap : DataFrame
        Typed datamap with `variable_id`, `ddt_role`, and
        `reconstruction_rule` columns.

    Returns
    -------
    list[dict]
        One entry per match, each with:
        - `reconstruct_variable`: the `reconstruct`-role variable whose rule
          contained the dynamic lookup.
        - `index_variable`: the variable read inside the dynamic `{...}`.
        - `family_prefix` / `family_suffix`: literal text around the brace.
        - `family_pattern`: regex (`^prefix\\d+suffix$`) used to resolve
          family membership.
        - `family_members`: sorted `variable_id`s in `datamap` matching
          `family_pattern` (excluding the reconstruct variable and the index
          variable themselves).

    Raises
    ------
    ValueError
        If `datamap` is missing `variable_id`, `ddt_role`, or
        `reconstruction_rule`.
    """
    missing = [c for c in ("variable_id", "ddt_role", "reconstruction_rule") if c not in datamap.columns]
    if missing:
        raise ValueError(f"datamap missing required column(s): {missing}")

    dm_dedup = datamap.drop_duplicates("variable_id")
    all_vids = dm_dedup["variable_id"].astype(str).tolist()
    reconstruct_rows = dm_dedup.loc[dm_dedup["ddt_role"].astype(str).eq("reconstruct")]

    results: list[dict[str, Any]] = []
    for _, row in reconstruct_rows.iterrows():
        vid = str(row["variable_id"])
        rule = str(row.get("reconstruction_rule") or "")
        for m in _DYNAMIC_LOOKUP_RE.finditer(rule):
            prefix, suffix, index_var = m.group("prefix"), m.group("suffix"), m.group("index_var")
            family_pattern = f"^{re.escape(prefix)}\\d+{re.escape(suffix)}$"
            family_re = re.compile(family_pattern)
            members = sorted(
                v for v in all_vids
                if v not in (vid, index_var) and family_re.match(v)
            )
            results.append({
                "reconstruct_variable": vid,
                "index_variable": index_var,
                "family_prefix": prefix,
                "family_suffix": suffix,
                "family_pattern": family_pattern,
                "family_members": members,
            })
    return results


def detect_parallel_attribute_family_candidates(
    datamap: pd.DataFrame,
    min_members_per_group: int = 2,
    min_instances: int = 2,
) -> list[dict[str, Any]]:
    """Mechanize Step 5's trigger (b) detection -- a content-is-identity
    loop built from several *parallel attribute-family* question_groups
    (e.g. `hBrand_N` / `hPAID_N` / `hROLE_N` repeated per DCM task slot)
    rather than trigger (a)'s indexed `reconstruction_rule` lookup. Before
    this function existed, trigger (b) had no mechanized detector at all --
    SKILL.md only described manual signals (read the spec's conditional-
    display text, eyeball `variable_label` equality across groups) for an
    analyst to apply by hand, which is exactly how `Brand_Val_10_14_2026`'s
    five-family `DCM1_tasks` loop was nearly missed entirely.

    Deliberately uses no variable-naming assumption (no digit-suffix regex,
    no stem parsing) -- two prior naming-based prototypes (digit-suffix
    exact match, then Jaccard-similarity suffix clustering) were rejected
    during design because they silently assume this project's `stem_N`
    convention, which is not universal. It also deliberately does not
    assume datamap row order reflects true survey-administration order
    globally -- a real counter-example in this same project (derived
    geography outputs `hCountry`/`Region_US`/etc. sit at row positions 4-11,
    *before* `S2`, the raw zip-code question they are derived from, at row
    position 72) disproves that as a global guarantee. Row order is used
    here only as a *local, self-verifying* per-cluster confidence signal
    (does this one candidate cluster's own instances repeat in a
    consistent pattern relative to each other?), never as a global
    assumption and never to silently decide a loop exists.

    Two structural signals, in two tiers of confidence:

    1. **Label-signature recurrence (content-based, always computed).**
       Group `datamap` rows by `question_group`; a group's "label
       signature" is the ordered tuple of its members' `variable_label`
       values. This mechanizes Step 5's own existing "content is identity"
       test (two groups with identical positional labels, e.g. two
       `("Att 5 Concept 1", "Att 5 Concept 2", "Att 5 Concept 3")` groups,
       are the same template repeated) into an automatic cluster-finder.
       Every label-signature template with at least `min_instances` groups
       of at least `min_members_per_group` members each is reported, with
       `confidence: "content_signature_only"` by default.

    2. **Row-order cycle confirmation (local, upgrades confidence when
       found).** Among templates discovered in (1), check whether several
       *different* templates' instances co-occur in a fixed, repeating,
       contiguous row-order cycle (e.g. one `hBrand_N` group immediately
       followed by one `hPAID_N` group, one `hROLE_N` group, etc., for
       every N). When such a joint cycle is found, every template
       participating in it is merged into one cluster entry with
       `confidence: "content_and_row_order"`, and any single-variable
       (`question_group` of size 1) riding inside every cycle window is
       tested as a candidate response/pick variable via value-cardinality
       matching (its `answer_code` count equals the cycle's slot count, or
       slot count + 1 for an opt-out code) -- reported in
       `response_variable_candidates` only when it rides inside a clean,
       fully-repeating cycle, never as a bare cardinality-only guess
       against the whole datamap (that fallback was tried during design
       and discarded: without the row-order cycle backing it, cardinality
       alone produces false positives against unrelated variables that
       coincidentally share a code count).

    Templates found in (1) that do **not** participate in any confirmed
    joint cycle are still reported (never silently dropped), but stay at
    `confidence: "content_signature_only"` with `response_variable_
    candidates: []` and a note directing the analyst to confirm instance
    correspondence and any response variable via the survey spec by hand
    -- this is the honest, documented limit of what row order can confirm
    when it does not happen to hold for a given cluster.

    This is a candidate-narrowing tool only, matching every other
    `detect_*_candidates` function in this module: it does not write
    `loop_instances`/`block_classification` manifest entries itself, and a
    `content_and_row_order` result is still not a substitute for the
    Step 5 manual confirmation (spec conditional-display text, label
    equality) before recording a disposition.

    Parameters
    ----------
    datamap : DataFrame
        Must contain `question_group`, `variable_id`, `variable_label`,
        and `answer_code`. Row order is read directly from `datamap` as
        supplied -- do not pre-sort by any other key before calling this.
    min_members_per_group : int, default 2
        Minimum member count for a `question_group` to be eligible as a
        template instance (excludes singletons, which are only ever
        considered as response-variable candidates, never as template
        members).
    min_instances : int, default 2
        Minimum number of repeating groups required for a label signature
        to be reported as a template at all.

    Returns
    -------
    list[dict]
        One entry per candidate cluster, each with:
        - `confidence`: `"content_and_row_order"` or
          `"content_signature_only"`.
        - `label_signatures`: list of the distinct ordered `variable_label`
          tuples involved (more than one only for a merged
          `content_and_row_order` cluster spanning several templates).
        - `question_groups`: list of every contributing `question_group`
          id, in datamap row order.
        - `variables`: sorted list of every member `variable_id`.
        - `n_instances`: number of repeating groups found per template.
        - `slot_count`: member count per group (the smallest, if templates
          in a merged cluster differ -- flagged in `note` when they do).
        - `response_variable_candidates`: list of
          `{"variable", "answer_code_count", "slot_count",
          "cardinality_match"}` dicts; empty unless `confidence ==
          "content_and_row_order"` and a singleton rode cleanly inside
          every cycle window.
        - `note`: human-readable caveat, always populated for
          `content_signature_only` clusters.

    Raises
    ------
    ValueError
        If `datamap` is missing `question_group`, `variable_id`,
        `variable_label`, or `answer_code`.
    """
    required = ("question_group", "variable_id", "variable_label", "answer_code")
    missing = [c for c in required if c not in datamap.columns]
    if missing:
        raise ValueError(f"datamap missing required column(s): {missing}")

    dm = datamap.copy()
    dm["_row_pos"] = range(len(dm))
    dm_dedup = dm.drop_duplicates("variable_id", keep="first")

    group_rows: dict[Any, list[pd.Series]] = {}
    for _, row in dm_dedup.iterrows():
        group_rows.setdefault(row["question_group"], []).append(row)

    group_meta: dict[Any, dict[str, Any]] = {}
    for grp, rows in group_rows.items():
        rows_sorted = sorted(rows, key=lambda r: r["_row_pos"])
        group_meta[grp] = {
            "variables": [str(r["variable_id"]) for r in rows_sorted],
            "label_signature": tuple(str(r["variable_label"]) for r in rows_sorted),
            "first_pos": rows_sorted[0]["_row_pos"],
            "size": len(rows_sorted),
        }

    ordered_groups = sorted(group_meta.keys(), key=lambda g: group_meta[g]["first_pos"])
    pos_index = {g: i for i, g in enumerate(ordered_groups)}

    # Tier 1: label-signature recurrence (content-based, no row-order dependency).
    sig_to_groups: dict[tuple[str, ...], list[Any]] = {}
    for grp, meta in group_meta.items():
        if meta["size"] < min_members_per_group:
            continue
        sig_to_groups.setdefault(meta["label_signature"], []).append(grp)

    templates = {
        sig: sorted(groups, key=lambda g: pos_index[g])
        for sig, groups in sig_to_groups.items()
        if len(groups) >= min_instances
    }
    group_to_sig = {g: sig for sig, groups in templates.items() for g in groups}
    singleton_groups = {g for g, m in group_meta.items() if m["size"] == 1}

    # Tier 2: row-order joint-cycle confirmation among Tier-1 templates.
    # Walk a RELEVANCE-FILTERED view of ordered_groups -- one that drops any
    # group that is neither a cycle-sig template member nor a singleton
    # (e.g. a one-off multi-member question/attention-check injected
    # mid-battery). Walking the raw, unfiltered row order instead would
    # make both the discovery and counting passes below brittle to a
    # single stray group: discovery would abort the whole cycle search the
    # instant it hit one, and counting (originally a FIXED-WIDTH window
    # slide over raw positions) would have its window phase silently
    # shifted by every such group, which was confirmed (via a synthetic
    # test) to silently drop the LAST instance's singleton/response
    # variable from `response_variable_candidates` without any error or
    # warning -- exactly the quietly-wrong-output failure mode this
    # detector exists to prevent. Dropping irrelevant groups up front
    # before walking makes the cycle genuinely local-content-based (one
    # real stray question, or arbitrarily many, between two loop instances
    # no longer breaks or silently truncates the cycle) and needs no
    # change to the discovery/counting logic itself, which already
    # tolerates singletons the identical way.
    relevant_groups = [g for g in ordered_groups if g in group_to_sig or g in singleton_groups]
    results: list[dict[str, Any]] = []
    consumed_groups: set[Any] = set()
    n = len(relevant_groups)
    i = 0
    while i < n:
        g = relevant_groups[i]
        if g not in group_to_sig or g in consumed_groups:
            i += 1
            continue
        first_sig = group_to_sig[g]
        j = i + 1
        cycle_sigs = [first_sig]
        while j < n:
            gj = relevant_groups[j]
            if gj in group_to_sig:
                sig_j = group_to_sig[gj]
                if sig_j == first_sig:
                    break
                cycle_sigs.append(sig_j)
                j += 1
            elif gj in singleton_groups:
                j += 1
            else:
                break
        cycle_len = j - i
        if cycle_len <= 1 or len(cycle_sigs) < 2:
            i += 1
            continue

        members_by_sig: dict[tuple[str, ...], list[Any]] = {s: [] for s in cycle_sigs}
        singles_by_cycle: dict[int, list[Any]] = {}
        k = i
        cycle_count = 0
        while k + cycle_len <= n:
            window = relevant_groups[k:k + cycle_len]
            window_sigs = [group_to_sig.get(w) for w in window if w in group_to_sig]
            if window_sigs != cycle_sigs:
                break
            cycle_count += 1
            for s in cycle_sigs:
                members_by_sig[s].extend(w for w in window if group_to_sig.get(w) == s)
            singles_by_cycle[cycle_count] = [w for w in window if w in singleton_groups]
            k += cycle_len

        if cycle_count < min_instances:
            i += 1
            continue

        slot_counts = {group_meta[templates[s][0]]["size"] for s in cycle_sigs}
        slot_count = min(slot_counts)
        response_candidates = []
        for cyc_idx, singles in singles_by_cycle.items():
            for sgrp in singles:
                for svid in group_meta[sgrp]["variables"]:
                    sub = dm.loc[dm["variable_id"].astype(str) == svid]
                    if sub.empty:
                        continue
                    n_codes = int(sub["answer_code"].nunique())
                    response_candidates.append({
                        "variable": svid,
                        "answer_code_count": n_codes,
                        "slot_count": slot_count,
                        "cardinality_match": n_codes in (slot_count, slot_count + 1),
                    })
        # Only keep candidates that matched cardinality in EVERY cycle window --
        # a singleton that only sometimes matches is not a confirmed response
        # variable, it is coincidence in some instances.
        confirmed_candidates = [
            c for c in response_candidates
            if c["cardinality_match"]
            and all(
                rc["cardinality_match"] for rc in response_candidates
                if rc["variable"] == c["variable"]
            )
        ]

        note = ""
        if len(slot_counts) > 1:
            note = (
                f"templates in this cluster have differing member counts {sorted(slot_counts)} -- "
                "slot_count uses the smallest; confirm the pick variable's true cardinality by hand."
            )

        results.append({
            "confidence": "content_and_row_order",
            "label_signatures": list(cycle_sigs),
            "question_groups": [g2 for s in cycle_sigs for g2 in members_by_sig[s]],
            "variables": sorted(v for s in cycle_sigs for g2 in members_by_sig[s] for v in group_meta[g2]["variables"]),
            "n_instances": cycle_count,
            "slot_count": slot_count,
            "response_variable_candidates": confirmed_candidates,
            "note": note,
        })
        consumed_groups.update(w for s in cycle_sigs for w in members_by_sig[s])
        i = k

    # Tier-1-only leftovers: recurring templates never folded into a confirmed
    # joint cycle above -- still reported, never silently dropped. Checked
    # per-GROUP (not per-signature): an interruption can cause a merged cycle
    # above to only consume a PREFIX of a template's own instances (e.g. 2 of
    # 8), and the remaining un-consumed instances must still be reported here
    # even though their signature was already "used" once -- marking the
    # whole signature used (rather than tracking exactly which groups were
    # actually consumed) was confirmed, via a synthetic two-interruption
    # test, to silently drop every un-consumed instance's variables from ALL
    # output entirely once ANY merged cycle touched that signature at all.
    for sig, groups in templates.items():
        remaining = [g2 for g2 in groups if g2 not in consumed_groups]
        if not remaining:
            continue
        results.append({
            "confidence": "content_signature_only",
            "label_signatures": [sig],
            "question_groups": list(remaining),
            "variables": sorted(v for g2 in remaining for v in group_meta[g2]["variables"]),
            "n_instances": len(remaining),
            "slot_count": group_meta[remaining[0]]["size"],
            "response_variable_candidates": [],
            "note": (
                "no consistent row-order cycle found linking this template to any "
                "other -- confirm instance correspondence and any associated "
                "response/pick variable via the survey spec by hand before "
                "recording a disposition."
            ),
        })

    return results


def find_undispositioned_parallel_family_candidates(
    datamap: pd.DataFrame,
    loop_instances: Sequence[Mapping[str, Any]],
    min_members_per_group: int = 2,
    min_instances: int = 2,
) -> list[dict[str, Any]]:
    """Step 5 trigger (b) completeness self-check: re-run
    `detect_parallel_attribute_family_candidates()` fresh and confirm every
    candidate cluster it finds has reached an explicit disposition -- a
    candidate is never allowed to silently reach Step 13 un-reviewed.

    A candidate cluster counts as dispositioned when EITHER of these holds:

    1. **Folded into a loop.** At least one `loop_instances` entry's own
       text (`note` plus `response_variables` plus any `instances`) cites
       every one of the cluster's member `variable_id`s as a literal
       substring. This uses the same deliberately simple citation approach
       already established in `find_undispositioned_loop_co_donation_hits`
       -- not a resolver, an auditable citation requirement, because many
       projects will not populate a fully-resolved per-instance variable
       list for a content-is-identity loop.
    2. **Explicitly reviewed and dismissed.** Every one of the cluster's
       member `variable_id`s has a `"Step 5"` disposition note somewhere in
       its own `reasoning` field in `datamap` -- for a cluster this
       detector flags that turns out NOT to need co-donation (e.g. a
       recurring label list reused for unrelated single-use grids, not a
       true repeating loop), the analyst records that finding in
       `reasoning` instead of fabricating a `loop_instances` entry for a
       non-loop. (Motivating case: `Brand_Val_10_14_2026`'s 28-brand-name
       list, reused verbatim across `S14`/`S14XDisp` and across
       `hBP1`/`hBP1Final`/`BP1`/`hBP2`/`hBP2Final`/`BP2`, is a genuine
       recurring label signature this detector correctly flags at
       `content_signature_only` confidence, but it is a pre-existing
       vendor-identity mechanism already reviewed elsewhere, not a new
       co-donation gap -- without path 2, this check would fail forever
       on a project containing it.)

    Returns a list of dicts (one per undispositioned cluster) with
    `confidence`, `variables`, and `n_instances` -- empty list means every
    cluster `detect_parallel_attribute_family_candidates()` finds has
    reached one of the two dispositions above.

    Raises
    ------
    ValueError
        If `datamap` is missing `reasoning` (required here for the
        Step-5-citation dismissal path, even though
        `detect_parallel_attribute_family_candidates()` itself does not
        need it).
    """
    if "reasoning" not in datamap.columns:
        raise ValueError("datamap missing required column(s): ['reasoning']")

    candidates = detect_parallel_attribute_family_candidates(
        datamap, min_members_per_group=min_members_per_group, min_instances=min_instances,
    )
    if not candidates:
        return []

    loop_texts = [
        " ".join(
            str(x) for x in (
                [loop.get("note", "")]
                + list(loop.get("response_variables") or [])
                + list(loop.get("instances") or [])
            )
        )
        for loop in (loop_instances or [])
    ]

    dm_dedup = datamap.drop_duplicates("variable_id")
    reasoning_by_var = dict(
        zip(dm_dedup["variable_id"].astype(str), dm_dedup["reasoning"].fillna("").astype(str))
    )

    hits: list[dict[str, Any]] = []
    for cand in candidates:
        variables = cand["variables"]
        covered_by_loop = any(
            all(vid in text for vid in variables)
            for text in loop_texts
        )
        covered_by_reasoning = all(
            "step 5" in reasoning_by_var.get(vid, "").lower() for vid in variables
        )
        if not (covered_by_loop or covered_by_reasoning):
            hits.append({
                "confidence": cand["confidence"],
                "variables": variables,
                "n_instances": cand["n_instances"],
            })
    return hits


def check_flagged_in_report(dm: pd.DataFrame, report_text: str) -> list[str]:
    """Return every `variable_id` with `flagged_for_review == 'TRUE'` in `dm`
    whose id string does not appear anywhere in `report_text` (enhancement
    #7, v3.18).

    SKILL.md requires every flagged row to actually be discussed in the
    Step 13 report, not merely marked in the datamap. This is a literal
    substring presence check (not a semantic one) -- a clean result means
    no flagged id was silently dropped from the write-up, not that its
    discussion is adequate. Call this once report draft text is available,
    before treating Step 13 as final.
    """
    flagged = dm.loc[dm["flagged_for_review"].astype(str).eq("TRUE"), "variable_id"].dropna().unique().tolist()
    return [vid for vid in flagged if str(vid) not in report_text]


def validate_and_finalize_datamap(
    dm: pd.DataFrame,
    coerce_int_columns: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
    columns: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Run the skill's Step 9 validation gauntlet and return the finalized datamap.

    Raises ValueError with a clear message on the first failed check so the
    analyst can fix the underlying classification, rather than silently
    writing an invalid gold datamap. `coerce_int_columns` is injected so this
    module has no hard dependency wiring assumptions beyond what's passed in.
    """
    dm = dm.copy()
    dm["flagged_for_review"] = dm["flagged_for_review"].fillna("")
    dm["flagged_review_note"] = dm["flagged_review_note"].fillna("")
    if "scale_exclude" not in dm.columns:
        dm["scale_exclude"] = ""

    validate_roles(dm)
    validate_gate_roles(dm)

    reconstruct_rows = dm[dm["ddt_role"].astype(str).eq("reconstruct")]
    for _, _row in reconstruct_rows.drop_duplicates(subset=["variable_id"]).iterrows():
        validate_reconstruction_rule_format(_row.get("reconstruction_rule", ""), str(_row["variable_id"]))

    invalid_types = sorted(set(dm["ddt_type"].astype(str)) - VALID_DDT_TYPES)
    if invalid_types:
        raise ValueError(f"Invalid ddt_type values: {invalid_types}")

    flagged_bad = dm["flagged_for_review"].astype(str).eq("TRUE") & dm["flagged_review_note"].astype(str).str.strip().eq("")
    if flagged_bad.any():
        raise ValueError("Found flagged_for_review rows without flagged_review_note")

    reasoning_bad = dm["reasoning"].astype(str).str.strip().eq("")
    if reasoning_bad.any():
        raise ValueError("Found rows without reasoning")

    cols = list(columns or STANDARD_DATAMAP_COLUMNS)
    for col in cols:
        if col not in dm.columns:
            dm[col] = ""
    dm = dm[cols]
    if coerce_int_columns is not None:
        dm = coerce_int_columns(dm)
    return dm


def save_gold_datamap(
    dm: pd.DataFrame,
    gold_path: Path,
    in_place_path: Path,
    read_datamap_csv: Callable[[Path], pd.DataFrame],
) -> pd.DataFrame:
    """Write the Step-9 gold datamap to its timestamped path AND overwrite
    the Step-1 input datamap in place, then verify the round-trip.

    SKILL.md's Step 9 documents a known failure mode: a run that only wrote
    the timestamped `gold_datamap_*.csv` and skipped the in-place overwrite
    of the typed datamap the project notebook's `reload_after_review()`
    re-reads. That silently feeds the stale, un-reviewed Pass-1 datamap
    (no `profiling`/`reconstruct` roles, no `gate_role` column) into every
    later gold export. This helper makes that mistake structurally
    impossible for any project runner that uses it: both writes happen
    together and are confirmed identical by re-reading both files back
    from disk and comparing `ddt_role`/`gate_role` value counts.

    `read_datamap_csv` is injected (rather than imported) so this module
    keeps zero hard dependency wiring assumptions beyond what's passed in.
    """
    gold_path = Path(gold_path)
    in_place_path = Path(in_place_path)
    dm.to_csv(gold_path, index=False)
    dm.to_csv(in_place_path, index=False)

    reloaded = read_datamap_csv(in_place_path)
    for col in ("ddt_role", "gate_role"):
        if col not in dm.columns or col not in reloaded.columns:
            continue
        before = dm.drop_duplicates("variable_id")[col].value_counts().sort_index()
        after = reloaded.drop_duplicates("variable_id")[col].value_counts().sort_index()
        if not before.equals(after):
            raise ValueError(
                f"In-place overwrite of {in_place_path.name} did not round-trip correctly for '{col}': "
                f"written={before.to_dict()} vs reloaded={after.to_dict()}"
            )
    return reloaded


def run_completion_audit(
    dm: pd.DataFrame,
    df: pd.DataFrame,
    gold_path: Path,
    in_place_path: Path,
    read_datamap_csv: Callable[[Path], pd.DataFrame],
    manifest: Mapping[str, Any] | None = None,
    datetime_sample_size: int = 50,
    datetime_parse_threshold: float = 0.8,
    ledger: "EvidenceLedger | None" = None,
    ledger_required_keys: Mapping[str, Sequence[str]] | None = None,
    ledger_save_path: Path | None = None,
    report_text: str | None = None,
    helpers_used: Sequence[str] | None = None,
    spec_text: str | None = None,
) -> dict[str, Any]:
    """Mandatory second-pass self-audit against the SKILL.md completion checklist.

    This exists because a real run (SMB_10_10_2026) reached a finished,
    human-readable Step 13 report while two checklist items were silently
    still open: a Step 3c datetime reclassification that `set_type()` can't
    apply (it guards on `question_type=='text'`, which is exactly the case
    Step 3c targets) and an unexecuted Step 9 gold/in-place parity re-check.
    Both were only caught by a manually-triggered re-audit after the report
    was already written. Call this function right before Step 13 (or
    immediately if re-auditing a finished run) so these checks are run every
    time instead of depending on an analyst remembering to re-derive them.

    A second real run (NetWireEdge_10_12_2026) reached the same finished
    state while a whole battery (EDGE12, 2 escape codes 98+100) was never
    evaluated by Step 3's type review at all -- the root cause (a
    `detect_type_reclassification_candidates()` bug limited to removing one
    escape code at a time) is fixed in v3.18, but check 5 below also adds a
    defense-in-depth re-scan so a *future* gap of this shape is caught here
    even if a different bug reintroduces it.

    Runs, with no project-specific literals of its own:
      1. Step 9 known-failure-mode parity check -- re-reads `gold_path` and
         `in_place_path` from disk and compares `ddt_type`/`ddt_role`/
         `gate_role` value counts (by `variable_id`).
      2. Step 0/4f mandatory vectorized helpers -- `detect_missingness_gates`,
         `detect_and_triage_value_gates`, `detect_indexed_reconstruction_dependencies`,
         run against `df`/`dm` and returned with their raw counts so the
         analyst can confirm every bucket is already explained by what's in
         `manifest` (nothing here auto-registers a gate).
      3. Step 3c datetime re-scan -- `detect_datetime_candidates` over every
         remaining `text`-typed variable in `dm`.
      4. Manifest completeness -- presence of the required top-level keys,
         if `manifest` is supplied.
      5. Step 3 type-reclassification completeness (v3.18) -- re-runs
         `detect_type_reclassification_candidates(dm)` fresh and fails if any
         candidate's question has neither been reclassified nor received any
         recorded `reasoning` -- i.e. reached no explicit disposition at all.
      6. Evidence-ledger completeness gate (v3.18, enhancements #1/#4) --
         when `ledger` and `ledger_required_keys` (a `{category: [keys...]}`
         mapping) are supplied, fails if any expected key has no logged
         record. Because only `run_gate_role_check`/`run_reconstruction_check`/
         `run_identity_tier3_scan`/`run_precursor_scan` write to the ledger,
         this also mechanizes "was the mandated helper actually invoked" --
         a hand-typed note with no corresponding call leaves no ledger entry.
      7. Evidence-ledger persistence (v3.18, enhancement #2) -- when `ledger`
         and `ledger_save_path` are supplied, writes the full ledger to disk
         (always, even when other checks fail) so the evidence trail survives
         the run instead of existing only in memory.
      8. Helper maturity surfacing (v3.18, enhancement #6) -- when
         `helpers_used` is supplied, attaches `maturity_summary(helpers_used)`
         so any `provisional`/`new`/`unknown` helper this run relied on is
         visible in the audit report rather than only in a static SKILL.md
         caution.
      9. Flagged-row/report cross-check (v3.18, enhancement #7) -- when
         `report_text` is supplied, fails if any `flagged_for_review=TRUE`
         variable id is missing from the report text entirely.
      10. Step 4a plumbing-sweep completeness (v3.20) -- re-runs
          `scan_plumbing_candidates(dm)` /
          `find_undispositioned_plumbing_hits()` fresh and fails if any
          title-level plumbing-pattern hit has no logged disposition
          (excluded-with-evidence, confirmed-not-plumbing note, or a
          `reconstruct` row with a populated `reconstruction_rule`). Added
          because the toolkit functions existed but were not themselves
          enforced by this audit -- a run could call them, see a
          nonempty result, and then still reach Step 13 without
          re-checking that every hit was actually resolved.
      11. Step 4a survey-spec hidden-variable citation completeness
          (v3.20) -- when `spec_text` is supplied, re-runs
          `extract_spec_hidden_declarations(spec_text)` /
          `find_undocumented_spec_hidden_vars(dm, declarations)` fresh and
          fails if any plausible spec-declared hidden/derived variable
          match still has no spec citation in its `reasoning`. Skipped
          (not run, not failed) when `spec_text` is not supplied -- same
          treatment as the manifest/ledger checks above.
      12. Step 4e presence-audit completeness (v3.20) -- also only when
          `spec_text` is supplied: reuses the same declarations and fails
          if any declared name has zero plausible datamap matches at all
          (`find_missing_spec_declared_variables`) -- the "is this
          variable missing entirely, not just uncited" half of the Step
          4e presence audit.
      13. Step 4b profiling-candidate completeness (v3.20) -- re-runs
          `scan_profiling_candidates(dm)` /
          `find_undispositioned_profiling_hits()` fresh and fails if any
          geographic/demographic/firmographic-pattern hit (including hits
          found only in `reasoning` text, not just `question_title`) has
          no logged disposition (`ddt_role == 'profiling'`, a `"Step 4b"`
          attitudinal-KPI-exception note, or the `reconstruct`/
          `derived_gate` hard-constraint move).
      14. Step 4d escape-code completeness (v3.20) -- re-runs
          `scan_escape_codes(dm)` / `find_undispositioned_escape_hits()`
          fresh, scoped to `ordinal`/`rating` variables, and fails if any
          escape-pattern-matching answer row has neither
          `scale_exclude == TRUE` nor a `"Step 4d"` note confirming it's a
          genuine scale point.
      21. Step 4i deterministic recode/collapse completeness -- re-runs
          `scan_deterministic_recode_candidates(dm, df)` /
          `find_undispositioned_recode_hits()` fresh and fails if any
          confirmed-deterministic (finer, collapsed) variable pair has no
          `"Step 4i"` disposition note on the collapsed side's `reasoning`
          (whether that disposition confirmed the recode as a `reconstruct`
          candidate or explicitly rejected the pairing) and is not already
          covered by an existing Step 6 `co_donation_unit` grouping (passed
          via `manifest['block_classification']` when `manifest` is
          supplied -- e.g. geography hierarchies, where the taxonomy
          mapping is deterministic but the variables are co-donated, not
          one reconstructed from the other). Added for the same reason as
          check 10 above: the scan function existed but nothing previously
          enforced that every hit it surfaced was actually resolved before
          Step 13.
      15. Step 4g mechanism-evidence completeness (v3.21) -- when
          `manifest` is supplied, re-runs
          `find_incomplete_mechanism_evidence_hits(manifest['derived_gates'])`
          fresh and fails if any `gate_confirmed_mechanism_unconfirmed`
          entry's `mechanism_confidence_note` is missing one or more of the
          six required evidence-record markers. This mechanizes what was
          previously only a prose "Self-check before proceeding" with no
          backing function -- see the adversarial-review audit referenced
          in CHANGELOG.md v3.21.
      16. Step 6 co-donation-unit consistency (v3.21) -- when `manifest` is
          supplied, re-runs
          `find_inconsistent_co_donation_blocks(manifest['block_classification'])`
          fresh and fails if any `conflict_type: 5a`/`5b` entry's "Affected
          blocks" are not ALL marked `recommendation: co_donation_unit`.
          Mechanizes the Step 6 "Self-check before proceeding to Step 7",
          which previously had no backing function either.
      22. Step 6 content-is-identity loop co-donation citation
          completeness (v3.22) -- when `manifest` is supplied, re-runs
          `find_undispositioned_loop_co_donation_hits(
          manifest['loop_instances'], manifest['block_classification'])`
          fresh and fails if any `loop_instances` entry with `loop_type:
          "content_is_identity"` and `requires_identity_matching: false`
          has no `co_donation_unit` block citing its `loop_id`/`stem` in
          `evidence` -- **or**, when that entry also sets
          `response_variables` (the loop's own forced-choice/MaxDiff/
          rating pick variable(s), e.g. `["DCM1_N"]`), any listed stem is
          not also cited in that same evidence pool. Covers BOTH Step 6
          item 0 triggers uniformly (indexed-lookup (a) and
          parallel-attribute-family (b)) rather than only trigger (b) --
          the two subtypes cannot be told apart from the manifest alone
          (both legitimately share `loop_type: "content_is_identity"` and
          both leave `instances` empty), so checking only one would risk
          a false positive against a correctly-handled loop of the other
          subtype. Distinct from check 16 above, which only re-verifies
          already-classified 5a/5b conflicts, not whether a Step 5 loop
          ever received a `block_classification` entry at all. Added
          after a real project (`Brand_Val_10_14_2026`) reached Step 13
          with a five-attribute-family DCM/conjoint loop never given any
          `block_classification` entry at all -- not a Type 5a/5b
          misclassification (check 16's scope) but a battery that never
          received a disposition in the first place. The
          `response_variables` sub-check (also v3.22) was added after
          finding that even a correctly-cited loop's `co_donation_unit`
          could still omit the loop's own pick/response variable
          (`DCM1_N` in the same project) -- grouping only the five
          attribute families together is not sufficient, since donating
          the pick variable from an independent donor would decouple a
          synthetic respondent's recorded choice from the stimulus
          content it was actually a response to.
      23. Step 5 trigger (b) parallel-attribute-family candidate
          completeness (v3.22) -- when `manifest` is supplied, re-runs
          `find_undispositioned_parallel_family_candidates(dm,
          manifest['loop_instances'])` fresh and fails if any recurring
          label-signature cluster `detect_parallel_attribute_family_candidates()`
          finds has neither been folded into a `loop_instances` entry (per
          check 22's citation rule) nor explicitly dismissed via a
          `"Step 5"` note in the cluster's own `reasoning` column (for a
          flagged cluster that turns out not to be a genuine repeating
          loop -- e.g. a reused vendor/brand-name list that appears in more
          than one unrelated grid). Distinct from check 22, which verifies
          loop_instances entries that already exist get a proper
          disposition; this check verifies the candidate was ever
          surfaced and looked at in the first place, mechanizing what was
          previously the entirely-manual Step 5/6 item 0 trigger (b)
          search.
      17. Step 7a question_group baseline-default completeness (v3.21) --
          re-runs `find_blank_question_group_rows(dm)` fresh and fails if
          any row still has a blank `question_group`, which Step 7a
          requires to always default to the row's own `question_id`.
      18. Step 8 flagged-row note completeness (v3.21) -- re-runs
          `find_unflagged_missing_notes(dm)` fresh and fails if any
          `flagged_for_review == TRUE` row has a blank
          `flagged_review_note`, which the datamap schema requires
          whenever a row is flagged.
      19. Step 11 section-presence completeness (v3.21) -- when
          `report_text` is supplied, re-runs
          `find_missing_step11_sections(report_text)` fresh and fails if
          any of the ten required Step 11 summary headings (Type changes
          through Spec availability) is missing from the drafted report,
          even if that section's content would have been empty. This
          mechanizes what was previously only a checklist line with no
          backing function.
      20. Step 12 subsection-presence completeness (v3.21) -- when
          `report_text` is supplied, re-runs
          `find_missing_step12_subsections(report_text)` fresh and fails
          if any of the five required 12a-12e subsections is missing from
          the drafted report, even if that category would have been
          genuinely empty. Mechanizes the same previously-unenforced
          checklist line for Step 12.

    Returns a report dict keyed by check name, each with at least a
    `status` ('pass'/'fail') and supporting `detail`. Raises `ValueError`
    immediately, listing every failing check, if any check is a hard fail
    (parity mismatch, a `high`-confidence datetime candidate not already
    typed `datetime`, an undispositioned type-reclassification candidate, a
    missing mandated ledger entry, an undispositioned plumbing/profiling/
    escape-code/recode-collapse hit, an uncited or missing spec-declared
    variable, a flagged row absent from the report, an incomplete Step 4g
    mechanism evidence record, an inconsistently-applied Step 6
    co-donation-unit classification, an uncited content-is-identity loop
    co-donation disposition, a blank Step 7a
    `question_group`, a flagged row with no note, or a missing Step 11/12
    required section/subsection heading)
    -- this function is meant to block a run from being declared complete
    rather than merely to log a warning.
    """
    report: dict[str, Any] = {}

    # 1. Step 9 known-failure-mode parity check.
    gold = read_datamap_csv(Path(gold_path))
    in_place = read_datamap_csv(Path(in_place_path))
    parity_detail: dict[str, Any] = {}
    parity_ok = True
    for col in ("ddt_type", "ddt_role", "gate_role"):
        if col not in gold.columns or col not in in_place.columns:
            continue
        g_counts = gold.drop_duplicates("variable_id")[col].value_counts().sort_index()
        i_counts = in_place.drop_duplicates("variable_id")[col].value_counts().sort_index()
        match = g_counts.equals(i_counts)
        parity_detail[col] = {
            "match": match,
            "gold": g_counts.to_dict(),
            "in_place": i_counts.to_dict(),
        }
        parity_ok = parity_ok and match
    report["step9_gold_in_place_parity"] = {
        "status": "pass" if parity_ok else "fail",
        "detail": parity_detail,
    }

    # 2. Step 0/4f mandatory vectorized helpers (surfaced, not auto-resolved).
    gates, ungated = detect_missingness_gates(df, datamap=dm)
    report["step0_4f_missingness_gates"] = {
        "status": "pass",
        "n_gates_found": len(gates),
        "n_ungated_columns": len(ungated),
        "detail": {"gates": gates, "ungated": ungated},
    }

    triage = detect_and_triage_value_gates(df, datamap=dm)
    report["step0_4f_value_gate_triage"] = {
        "status": "pass",
        "bucket_counts": {name: len(bucket) for name, bucket in triage.items()},
        "detail": triage,
    }

    indexed_recon = detect_indexed_reconstruction_dependencies(dm)
    report["step5_indexed_reconstruction_dependencies"] = {
        "status": "pass",
        "n_found": len(indexed_recon),
        "detail": indexed_recon,
    }

    parallel_family_candidates = detect_parallel_attribute_family_candidates(dm)
    report["step5_parallel_attribute_family_candidates"] = {
        "status": "pass",
        "n_found": len(parallel_family_candidates),
        "n_content_and_row_order": sum(
            1 for c in parallel_family_candidates if c["confidence"] == "content_and_row_order"
        ),
        "detail": parallel_family_candidates,
    }

    # 3. Step 3c datetime re-scan over every remaining text-typed variable.
    datetime_candidates = detect_datetime_candidates(
        df, dm, sample_size=datetime_sample_size, parse_threshold=datetime_parse_threshold,
    )
    high_conf_missed = (
        datetime_candidates[datetime_candidates["confidence"].eq("high")]
        if not datetime_candidates.empty else datetime_candidates
    )
    report["step3c_datetime_rescan"] = {
        "status": "fail" if not high_conf_missed.empty else "pass",
        "n_candidates": len(datetime_candidates),
        "detail": datetime_candidates,
    }

    # 4. Manifest completeness (optional -- only if a manifest was supplied).
    if manifest is not None:
        required_keys = [
            "project_id", "generated_at", "source_files",
            "routing_gates", "derived_gates", "loop_instances",
        ]
        missing_keys = [k for k in required_keys if k not in manifest]
        report["step10_manifest_completeness"] = {
            "status": "fail" if missing_keys else "pass",
            "missing_keys": missing_keys,
        }

    # 5. Step 3 type-reclassification completeness (v3.18, root-caused by the
    # EDGE12 incident: a candidate must reach an explicit disposition --
    # either its ddt_type actually changed, or reasoning was recorded for
    # its question -- not merely surfaced and silently left untouched).
    type_candidates = detect_type_reclassification_candidates(dm)
    undispositioned: list[str] = []
    if not type_candidates.empty:
        has_reasoning = (
            dm.assign(_has_reason=dm["reasoning"].fillna("").astype(str).str.strip().ne(""))
            .groupby("question_id")["_has_reason"].any()
        )
        current_ddt_type = dm.drop_duplicates("question_id").set_index("question_id")["ddt_type"]
        for _, cand in type_candidates.iterrows():
            qid = cand["question_id"]
            type_changed = str(current_ddt_type.get(qid, "")) != str(cand["current_type"])
            if not type_changed and not bool(has_reasoning.get(qid, False)):
                undispositioned.append(qid)
    report["step3_type_reclassification_completeness"] = {
        "status": "fail" if undispositioned else "pass",
        "n_candidates": len(type_candidates),
        "undispositioned_question_ids": undispositioned,
        "detail": type_candidates,
    }

    # 6/7. Evidence-ledger completeness gate + persistence (v3.18, enhancements #1/#2/#4).
    if ledger is not None and ledger_required_keys:
        ledger_detail: dict[str, Any] = {}
        ledger_ok = True
        for category, expected_keys in ledger_required_keys.items():
            missing_for_category = ledger.missing(category, expected_keys)
            ledger_detail[category] = {
                "missing_keys": missing_for_category,
                "n_expected": len(list(expected_keys)),
            }
            if missing_for_category:
                ledger_ok = False
        report["evidence_ledger_completeness"] = {
            "status": "pass" if ledger_ok else "fail",
            "detail": ledger_detail,
        }
    if ledger is not None and ledger_save_path is not None:
        ledger.save_csv(Path(ledger_save_path))
        report["evidence_ledger_persisted"] = {"status": "pass", "path": str(ledger_save_path)}

    # 8. Helper maturity surfacing (v3.18, enhancement #6) -- informational
    # only, never a hard fail: a provisional helper is a reason for extra
    # human scrutiny, not grounds to block the run.
    if helpers_used is not None:
        summary = maturity_summary(helpers_used)
        non_validated = summary[summary["maturity"].ne("validated")]
        report["helper_maturity"] = {
            "status": "pass",
            "n_non_validated": len(non_validated),
            "detail": summary,
        }

    # 9. Flagged-row/report cross-check (v3.18, enhancement #7).
    if report_text is not None:
        missing_from_report = check_flagged_in_report(dm, report_text)
        report["step13_flagged_rows_in_report"] = {
            "status": "fail" if missing_from_report else "pass",
            "missing_variable_ids": missing_from_report,
        }

        # 19/20. Step 11 section-presence and Step 12 subsection-presence
        # completeness (v3.21) -- only when report_text is supplied, same
        # treatment as check 9 above.
        missing_step11 = find_missing_step11_sections(report_text)
        report["step11_section_completeness"] = {
            "status": "fail" if missing_step11 else "pass",
            "missing_sections": missing_step11,
        }

        missing_step12 = find_missing_step12_subsections(report_text)
        report["step12_subsection_completeness"] = {
            "status": "fail" if missing_step12 else "pass",
            "missing_subsections": missing_step12,
        }

    # 10. Step 4a plumbing-sweep completeness (v3.20).
    plumbing_scan = scan_plumbing_candidates(dm)
    undispositioned_plumbing = find_undispositioned_plumbing_hits(plumbing_scan)
    report["step4a_plumbing_completeness"] = {
        "status": "fail" if not undispositioned_plumbing.empty else "pass",
        "n_scanned_hits": len(plumbing_scan),
        "undispositioned_variable_ids": (
            undispositioned_plumbing["variable_id"].tolist()
            if not undispositioned_plumbing.empty else []
        ),
        "detail": undispositioned_plumbing,
    }

    # 11. Step 4a survey-spec hidden-variable citation completeness (v3.20)
    # -- only runs when spec_text is supplied, mirroring how the manifest/
    # ledger checks above are skipped (not failed) when their optional
    # input isn't provided.
    if spec_text is not None:
        spec_declarations = extract_spec_hidden_declarations(spec_text)
        undocumented_spec_vars = find_undocumented_spec_hidden_vars(dm, spec_declarations)
        report["step4a_spec_citation_completeness"] = {
            "status": "fail" if not undocumented_spec_vars.empty else "pass",
            "n_declarations_found": len(spec_declarations),
            "undocumented_variable_ids": (
                undocumented_spec_vars["variable_id"].tolist()
                if not undocumented_spec_vars.empty else []
            ),
            "detail": undocumented_spec_vars,
        }

        # 12. Step 4e presence-audit completeness (v3.20) -- same
        # spec_declarations as check 11, tested the other direction: does
        # every declared name have *any* plausible datamap match at all.
        missing_spec_vars = find_missing_spec_declared_variables(dm, spec_declarations)
        report["step4e_presence_audit_completeness"] = {
            "status": "fail" if not missing_spec_vars.empty else "pass",
            "missing_spec_variable_names": (
                missing_spec_vars["spec_variable_name"].tolist()
                if not missing_spec_vars.empty else []
            ),
            "detail": missing_spec_vars,
        }

    # 13. Step 4b profiling-candidate completeness (v3.20).
    profiling_scan = scan_profiling_candidates(dm)
    undispositioned_profiling = find_undispositioned_profiling_hits(profiling_scan)
    report["step4b_profiling_completeness"] = {
        "status": "fail" if not undispositioned_profiling.empty else "pass",
        "n_scanned_hits": len(profiling_scan),
        "undispositioned_variable_ids": (
            undispositioned_profiling["variable_id"].tolist()
            if not undispositioned_profiling.empty else []
        ),
        "detail": undispositioned_profiling,
    }

    # 14. Step 4d escape-code completeness (v3.20).
    escape_scan = scan_escape_codes(dm)
    undispositioned_escape = find_undispositioned_escape_hits(escape_scan)
    report["step4d_escape_code_completeness"] = {
        "status": "fail" if not undispositioned_escape.empty else "pass",
        "n_scanned_hits": len(escape_scan),
        "undispositioned_variable_ids": (
            sorted(undispositioned_escape["variable_id"].astype(str).unique().tolist())
            if not undispositioned_escape.empty else []
        ),
        "detail": undispositioned_escape,
    }

    # 21. Step 4i deterministic recode/collapse completeness -- re-runs
    # `scan_deterministic_recode_candidates(dm, df)` /
    # `find_undispositioned_recode_hits()` fresh and fails if any confirmed
    # deterministic (finer, collapsed) pair has no logged disposition on
    # the collapsed side (a "Step 4i" note, whether it confirmed the recode
    # or explicitly rejected the pairing) and is not already covered by an
    # existing Step 6 co_donation_unit grouping (passed via
    # `manifest['block_classification']` when `manifest` is supplied).
    # Unconditional, like checks 10/13/14 above -- needs only dm/df;
    # block_classification is an optional refinement, not a prerequisite.
    recode_scan = scan_deterministic_recode_candidates(dm, df)
    recode_block_classification = (
        (manifest or {}).get("block_classification") if manifest is not None else None
    )
    undispositioned_recode = find_undispositioned_recode_hits(
        recode_scan, dm, block_classification=recode_block_classification
    )
    report["step4i_recode_collapse_completeness"] = {
        "status": "fail" if not undispositioned_recode.empty else "pass",
        "n_scanned_hits": len(recode_scan),
        "undispositioned_pairs": (
            list(zip(
                undispositioned_recode["finer_variable"],
                undispositioned_recode["collapsed_variable"],
            )) if not undispositioned_recode.empty else []
        ),
        "detail": undispositioned_recode,
    }

    # 15/16. Step 4g mechanism-evidence completeness and Step 6
    # co-donation-unit consistency (v3.21) -- only when manifest is
    # supplied, same treatment as check 4's manifest-key check above.
    if manifest is not None:
        derived_gates_list = manifest.get("derived_gates") or []
        incomplete_evidence = find_incomplete_mechanism_evidence_hits(derived_gates_list)
        report["step4g_mechanism_evidence_completeness"] = {
            "status": "fail" if incomplete_evidence else "pass",
            "n_unconfirmed_mechanism_gates": sum(
                1 for dg in derived_gates_list
                if dg.get("mechanism_confidence") == "gate_confirmed_mechanism_unconfirmed"
            ),
            "incomplete_gate_ids": [hit["gate_id"] for hit in incomplete_evidence],
            "detail": incomplete_evidence,
        }

        block_classification_list = manifest.get("block_classification") or []
        inconsistent_blocks = find_inconsistent_co_donation_blocks(block_classification_list)
        report["step6_co_donation_unit_consistency"] = {
            "status": "fail" if inconsistent_blocks else "pass",
            "inconsistent_block_ids": [hit["block_id"] for hit in inconsistent_blocks],
            "detail": inconsistent_blocks,
        }

        # 22. Step 6 content-is-identity parallel-attribute-family loop
        # co-donation completeness (v3.22).
        loop_instances_list = manifest.get("loop_instances") or []
        undispositioned_loop_hits = find_undispositioned_loop_co_donation_hits(
            loop_instances_list, block_classification_list
        )
        report["step6_loop_co_donation_completeness"] = {
            "status": "fail" if undispositioned_loop_hits else "pass",
            "undispositioned_loop_ids": [hit["loop_id"] for hit in undispositioned_loop_hits],
            "detail": undispositioned_loop_hits,
        }

        # 23. Step 5 trigger (b) parallel-attribute-family candidate
        # completeness (v3.22) -- re-runs
        # find_undispositioned_parallel_family_candidates(dm,
        # manifest['loop_instances']) fresh and fails if any recurring
        # label-signature cluster has neither been folded into a
        # loop_instances entry nor explicitly dismissed via a "Step 5"
        # reasoning note. Distinct from check 22 above: check 22 verifies
        # loop_instances entries that already exist get a proper
        # co_donation_unit disposition; this check verifies the candidate
        # was ever surfaced and looked at in the first place -- closing the
        # front-end gap that let Brand_Val_10_14_2026's DCM1_tasks loop go
        # undetected until an analyst happened to notice it by hand.
        undispositioned_parallel_family_hits = find_undispositioned_parallel_family_candidates(
            dm, loop_instances_list
        )
        report["step5_parallel_family_candidate_completeness"] = {
            "status": "fail" if undispositioned_parallel_family_hits else "pass",
            "n_undispositioned": len(undispositioned_parallel_family_hits),
            "detail": undispositioned_parallel_family_hits,
        }

    # 17. Step 7a question_group baseline-default completeness (v3.21).
    blank_question_group = find_blank_question_group_rows(dm)
    report["step7a_question_group_baseline_completeness"] = {
        "status": "fail" if not blank_question_group.empty else "pass",
        "n_blank_rows": len(blank_question_group),
        "detail": blank_question_group,
    }

    # 18. Step 8 flagged-row note completeness (v3.21).
    unflagged_missing_notes = find_unflagged_missing_notes(dm)
    report["step8_flagged_row_note_completeness"] = {
        "status": "fail" if not unflagged_missing_notes.empty else "pass",
        "n_missing_notes": len(unflagged_missing_notes),
        "variable_ids": (
            unflagged_missing_notes["variable_id"].tolist()
            if "variable_id" in unflagged_missing_notes.columns else []
        ),
        "detail": unflagged_missing_notes,
    }

    hard_fails = [name for name, result in report.items() if result.get("status") == "fail"]
    if hard_fails:
        raise ValueError(
            "run_completion_audit found unresolved completion-checklist gap(s) in: "
            f"{hard_fails}. Inspect the returned report dict's 'detail' for each before "
            "declaring Step 13 done -- do not catch and ignore this error."
        )
    return report


# ---------------------------------------------------------------------------
# Two-session split support (v3.23)
#
# The SKILL runs as two separate sessions to keep each session's context
# under ~20,000 tokens:
#
#   Session 1 (Steps 0-4): prescreen, type review, role/gate review,
#     reconstruction rules, evidence records. Ends by calling
#     write_handoff() to package its completed state into a portable JSON.
#
#   Session 2 (Steps 5-14): loads the handoff via load_handoff(), then
#     runs loop/battery analysis, block conflicts, manifest assembly,
#     validation, and Step 14 self-review.
#
# IMPORTANT — handoff vs. checkpoint distinction:
#
#   Checkpoints  (_checkpoint_<project>/ + _resume_state_<project>.json)
#     are INTRA-session scratch state. They exist so that if Session 1 is
#     interrupted mid-run (e.g. context compaction at Step 3), the other
#     Claude can resume from where it stopped rather than starting over.
#     They are created automatically by save_step_checkpoint() after each
#     step and are DELETED once Session 1 finishes successfully (Step 9).
#     They are not deliverables and must never be passed to Session 2.
#
#   The handoff file  (_handoff_<project>.json)
#     is an INTER-session deliberate export. It is written once, at the
#     end of Session 1, after all checkpoints have been cleaned up. It
#     packages the paths, ledger state, and open items that Session 2 needs
#     into a single portable artifact. It is NOT a checkpoint — it must
#     survive between sessions and must be explicitly passed to Session 2
#     by the analyst.
#
# StepCheckpointManager provides a higher-level interface for per-step
# non-dm state (decision tables, candidate lists, gate findings) that the
# existing save_step_checkpoint() / load_resume_state() pair does not cover
# (those handle the dm DataFrame and resume state only). Use
# StepCheckpointManager for everything else: block_conflict tables,
# prescreen candidate CSVs, gate findings dicts, etc.
# ---------------------------------------------------------------------------


class StepCheckpointManager:
    """Per-step non-dm checkpoint manager for the ddt-review two-session split.

    Stores arbitrary step outputs (DataFrames, dicts, lists) in
    ``work/_checkpoint_<project>/`` using plain CSV (for DataFrames) or
    JSON (for everything else), making them human-inspectable and
    consistent with every other artifact this skill produces.

    Usage::

        ckpt = StepCheckpointManager(project, work_dir)

        # At the start of a step — load prior result if it exists:
        candidates = ckpt.load_if_exists("4f", "gate_candidates")
        if candidates is None:
            candidates = run_full_prescreen(...)
            ckpt.save("4f", "gate_candidates", candidates)

        # At the end of a step — save any non-dm result:
        ckpt.save("6", "block_conflicts", conflicts_df)

    The checkpoint directory is scratch state. Delete it (along with
    ``_resume_state_<project>.json``) once Session 1's Step 9 completes
    and the gold datamap has been validated and saved.  Never pass
    checkpoint files to Session 2 — use ``write_handoff()`` for that.
    """

    def __init__(self, project: str, work_dir: str | Path) -> None:
        self.project = project
        self.checkpoint_dir = Path(work_dir) / f"_checkpoint_{project}"
        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, step_id: str, key: str, is_df: bool) -> Path:
        ext = "csv" if is_df else "json"
        safe_key = re.sub(r"[^\w\-]", "_", key)
        return self.checkpoint_dir / f"step_{step_id}_{safe_key}.{ext}"

    def save(self, step_id: str, key: str, data: Any) -> Path:
        """Persist *data* for step *step_id* under name *key*.

        DataFrames are written as CSV (``index=False``); everything else as
        JSON.  Returns the path written.
        """
        if isinstance(data, pd.DataFrame):
            p = self._path(step_id, key, is_df=True)
            data.to_csv(p, index=False)
        else:
            p = self._path(step_id, key, is_df=False)
            p.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        return p

    def load_if_exists(
        self, step_id: str, key: str, as_dataframe: bool | None = None
    ) -> Any | None:
        """Return the saved value for (*step_id*, *key*), or ``None`` if absent.

        Pass ``as_dataframe=True`` to force CSV→DataFrame loading when the
        file extension alone is ambiguous.  For JSON files, returns the
        decoded Python object.  Returns ``None`` — never raises — when the
        checkpoint does not exist.
        """
        csv_path = self._path(step_id, key, is_df=True)
        json_path = self._path(step_id, key, is_df=False)

        if csv_path.exists() and (as_dataframe is not False):
            try:
                return pd.read_csv(csv_path)
            except Exception:
                return None
        if json_path.exists():
            try:
                raw = json.loads(json_path.read_text(encoding="utf-8"))
                if as_dataframe:
                    return pd.DataFrame(raw)
                return raw
            except Exception:
                return None
        return None

    def exists(self, step_id: str, key: str) -> bool:
        """Return True if a checkpoint exists for (*step_id*, *key*)."""
        return (
            self._path(step_id, key, is_df=True).exists()
            or self._path(step_id, key, is_df=False).exists()
        )


# ---------------------------------------------------------------------------
# Handoff: write (Session 1 end) and load (Session 2 start)
# ---------------------------------------------------------------------------

#: Required top-level keys in a valid handoff file.
_HANDOFF_REQUIRED_KEYS: tuple[str, ...] = (
    "project_id",
    "gold_datamap_path",
    "evidence_ledger_path",
    "step_log_path",
    "open_items",
    "session_a_summary",
    "timestamp",
)


def write_handoff(
    project: str,
    work_dir: str | Path,
    gold_datamap_path: str | Path,
    evidence_ledger_path: str | Path,
    step_log_path: str | Path,
    open_items: list[str],
    session_a_summary: str,
    extra: Mapping[str, Any] | None = None,
) -> Path:
    """Write the Session A handoff file to ``work/_handoff_<project>.json``.

    Called **once**, at the very end of Session A, after Step 4i completes
    and ``run_completion_audit()`` has passed for the Steps 0-4 scope.
    Session A does NOT run Steps 5-14 — those belong to Session B.

    What Session A must have done before calling this:
      - ``save_step_checkpoint()`` called after Step 4i so the intermediate
        enriched datamap exists on disk.
      - ``run_completion_audit(ledger_save_path=...)`` passed, writing the
        EvidenceLedger (Steps 0-4 evidence records) to disk.
      - ``_step_log_<project>.jsonl`` exists and covers Steps 0-4i.

    It packages the paths and state that Session B needs into a single
    portable JSON.  The analyst passes this file path to the Session B run.

    Parameters
    ----------
    project:
        Project identifier (used in the output filename).
    work_dir:
        The project's ``work/`` directory.
    gold_datamap_path:
        Absolute path to the enriched datamap CSV to pass to Session B.
        In Session A this is the intermediate checkpoint written by
        ``save_step_checkpoint()`` after Step 4i — NOT the final gold datamap
        (Session B produces that at its Step 9). The parameter is named
        ``gold_datamap_path`` for API consistency; Session B's ``load_handoff()``
        loads it as the starting ``dm`` regardless of how complete it is.
    evidence_ledger_path:
        Absolute path to the serialised ``EvidenceLedger`` CSV written via
        ``run_completion_audit(ledger_save_path=...)``.
    step_log_path:
        Absolute path to ``_step_log_<project>.jsonl``.
    open_items:
        JSON-serialisable list of unresolved findings, flagged variables, or
        decisions that Session B must address before proceeding.  Use ``[]``
        if Session A ended with no open items.
    session_a_summary:
        Plain-text paragraph (1-3 sentences) summarising what Session A
        found — type changes, gate count, reconstruct variables, any
        significant flags.  Session B reads this as its first orientation.
    extra:
        Optional dict of additional metadata to include (e.g. survey_data_path,
        manifest_path, spec_path).  Keys must not conflict with the required
        keys above.

    Returns
    -------
    Path
        The path the handoff file was written to.

    Raises
    ------
    ValueError
        If any required path does not exist on disk, or if ``extra`` contains
        a key that shadows a required key.
    """
    work_dir = Path(work_dir)

    # Validate paths exist
    for label, p in [
        ("gold_datamap_path", gold_datamap_path),
        ("evidence_ledger_path", evidence_ledger_path),
        ("step_log_path", step_log_path),
    ]:
        resolved = Path(p)
        if not resolved.exists():
            raise ValueError(
                f"write_handoff: {label}={p!r} does not exist on disk. "
                "Session A must complete Step 4i and run_completion_audit() before writing the handoff."
            )

    # Validate extra keys do not shadow required keys
    if extra:
        shadowed = set(extra) & set(_HANDOFF_REQUIRED_KEYS)
        if shadowed:
            raise ValueError(
                f"write_handoff: extra keys shadow required handoff fields: {shadowed}"
            )

    handoff: dict[str, Any] = {
        "project_id": project,
        "gold_datamap_path": str(Path(gold_datamap_path).resolve()),
        "evidence_ledger_path": str(Path(evidence_ledger_path).resolve()),
        "step_log_path": str(Path(step_log_path).resolve()),
        "open_items": list(open_items),
        "session_a_summary": str(session_a_summary),
        "timestamp": now_iso(),
    }
    if extra:
        handoff.update(extra)

    handoff_path = work_dir / f"_handoff_{project}.json"
    tmp_path = handoff_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(handoff, indent=2), encoding="utf-8")
    tmp_path.replace(handoff_path)
    return handoff_path


def load_handoff(
    handoff_path: str | Path,
    read_datamap_csv_fn: Callable | None = None,
) -> dict[str, Any]:
    """Load and validate the Session-1 handoff file at Session 2 start.

    This is the **first call Session 2 makes**, before any other step.  It
    reads the handoff JSON, validates all required fields are present and
    that the referenced files exist on disk, and returns a dict containing:

    - All handoff fields (``project_id``, ``gold_datamap_path``, etc.)
    - ``"dm"`` — the gold datamap DataFrame (loaded with
      ``read_datamap_csv_fn`` if supplied, else ``pd.read_csv``).
    - ``"ledger"`` — the ``EvidenceLedger`` restored from
      ``evidence_ledger_path``.

    Parameters
    ----------
    handoff_path:
        Path to ``_handoff_<project>.json`` written by Session 1.
    read_datamap_csv_fn:
        The ``tango.prep.io_utils.read_datamap_csv`` function.  Pass this
        to avoid the ``"None"``→``NaN`` bug that ``pd.read_csv`` has on
        answer labels.  If ``None``, falls back to ``pd.read_csv`` with a
        warning.

    Returns
    -------
    dict
        All handoff fields plus ``"dm"`` and ``"ledger"``.

    Raises
    ------
    ValueError
        If the handoff file is missing, unparseable, missing required keys,
        or any referenced path does not exist on disk.
    FileNotFoundError
        If ``handoff_path`` itself does not exist.
    """
    handoff_path = Path(handoff_path)
    if not handoff_path.exists():
        raise FileNotFoundError(
            f"load_handoff: handoff file not found at {handoff_path!r}. "
            "Ensure Session 1 completed and write_handoff() was called."
        )

    try:
        handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"load_handoff: cannot parse {handoff_path!r}: {exc}") from exc

    # Validate required keys
    missing_keys = [k for k in _HANDOFF_REQUIRED_KEYS if k not in handoff]
    if missing_keys:
        raise ValueError(
            f"load_handoff: handoff file is missing required keys: {missing_keys}. "
            "Was this file written by write_handoff()?"
        )

    # Validate referenced paths exist
    for key in ("gold_datamap_path", "evidence_ledger_path", "step_log_path"):
        p = Path(handoff[key])
        if not p.exists():
            raise ValueError(
                f"load_handoff: {key}={handoff[key]!r} referenced in handoff does not "
                "exist on disk. Has the work directory been moved or cleaned up?"
            )

    # Load gold datamap
    dm_path = Path(handoff["gold_datamap_path"])
    if read_datamap_csv_fn is not None:
        dm = read_datamap_csv_fn(dm_path)
    else:
        import warnings
        warnings.warn(
            "load_handoff: read_datamap_csv_fn not supplied — falling back to "
            "pd.read_csv(), which converts the string answer label 'None' to NaN. "
            "Pass read_datamap_csv from tango.prep.io_utils to avoid this.",
            stacklevel=2,
        )
        dm = pd.read_csv(dm_path)

    # Restore EvidenceLedger
    ledger = EvidenceLedger.load(handoff["evidence_ledger_path"])

    result = dict(handoff)
    result["dm"] = dm
    result["ledger"] = ledger
    return result


def build_manifest(
    project_id: str,
    source_files: Mapping[str, Any],
    routing_gates: Sequence[Mapping[str, Any]] = (),
    derived_gates: Sequence[Mapping[str, Any]] = (),
    loop_instances: Sequence[Mapping[str, Any]] = (),
    sequence_groups: Sequence[Mapping[str, Any]] = (),
    block_classification: Sequence[Mapping[str, Any]] = (),
    value_subset_constraints: Sequence[Mapping[str, Any]] = (),
    primary_routing_split: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the Step 10 routing-manifest dict from caller-supplied findings.

    This function only shapes/serializes whatever project-specific findings
    the analyst passes in; it introduces no gate/variable names of its own.
    Validates `derived_gates` against ATHENA's actual expected schema
    (`validate_derived_gates_schema`) and `loop_instances` against
    `validate_loop_instances_format` before assembling -- raises ValueError
    rather than silently writing a manifest ATHENA will not link correctly.
    """
    validate_derived_gates_schema(derived_gates)
    validate_loop_instances_format(loop_instances)
    manifest: dict[str, Any] = {
        "project_id": project_id,
        "generated_at": now_iso(),
        "source_files": dict(source_files),
        "routing_gates": list(routing_gates),
        "derived_gates": list(derived_gates),
        "loop_instances": list(loop_instances),
        "sequence_groups": list(sequence_groups),
        "block_classification": list(block_classification),
        "value_subset_constraints": list(value_subset_constraints),
    }
    if primary_routing_split is not None:
        manifest["primary_routing_split"] = dict(primary_routing_split)
    if extra:
        manifest.update(extra)
    return manifest


def write_manifest(manifest: Mapping[str, Any], path: Path) -> None:
    """Write a manifest dict to `path` as indented JSON."""
    Path(path).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
