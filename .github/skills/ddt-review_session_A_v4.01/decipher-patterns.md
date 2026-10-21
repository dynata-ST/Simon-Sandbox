# Decipher Platform Patterns

Variable patterns specific to Decipher (Forsta) surveys.
Reference this file when reviewing Decipher-sourced datamaps.

## Plumbing variables → `excluded`

### Presentation order metadata
- `_Order` suffix in `question_id` (e.g. `QA25_Order`, `QS40_Order`)
- Title: "Data node for time data"
- Captures item randomization order, not respondent answers
- Type: `ranking` (sequential integers), Role: `excluded`

### Response timing data
- `_Timer` suffix in `question_id` (e.g. `QS40_Timer`, `QA25_Timer`)
- Title: "Data node for time data"
- `question_type`: `float`
- Captures time spent on each question in seconds
- Type: `numeric` (correct from Pass 1), Role: `excluded`

### Routing dummies
- `d`-prefix question_ids with "Dummy" in the title
- Examples: `dCurrency`, `dText_Orgn`, `dTypeX`, `dTypeY`
- Used for Decipher piping and display logic

### URL/session parameters
- `psid`, `ppid`, `sp`, `pp`, `sc`, `fbs`, `ch`, `W`, `C`, `tm`, `jumpto`
- Title often contains "from URL" or "from source"
- Used for panel routing and session tracking

### Status/metadata
- `status` — participant completion status
- `vStatus` — validation status
- `record` — internal record ID
- `uuid` — respondent unique identifier
- `markers` — Decipher internal markers
- `settings` — survey settings reference

### Algorithm/recode intermediates
- Variables with `xW3`, `xAnnual`, or similar transformation suffixes
- Variables with `ALG` in the question_id (e.g. `QALG_EXP`, `QALG_PRE`)
- Computed from other variables, not direct respondent data

## Formatting directives in answer labels

Decipher injects display-logic tags into answer labels. Ignore when
evaluating semantic meaning:
- `{@exclusive::scales@}` — marks an exclusive option in a grid
- Other `{@...@}` patterns — various display/routing directives

## Variable ID conventions

- `QS*` — Screener section questions
- `QA*` — Main survey (Section A) questions
- `QD*` — Demographics section questions
- `QP*` — Panel/profiling questions
- `r1`, `r2`, … suffixes — grid row items
- `r98oe`, `r99oe` — open-ended "other specify" fields
