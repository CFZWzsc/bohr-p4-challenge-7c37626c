---
name: mathml-symbolic-verifier
description: Offline scientific equation auditing skill for parsing JATS/MathML XML formula nodes (publisher-source.xml, source-formulas.xml), tracing three-tier symbol provenance, checking 7-base SI dimensional homogeneity and symbolic/numerical consistency, and enforcing strict missing-formula abstention without reverse-engineering or zero-filling.
---

# MathML Symbolic & Dimensional Equation Verifier

## Purpose & Trigger Boundaries

Use this skill to transform raw scientific articles and structured publisher formula XML into traceable, dimensionally verified, and reproducible mathematical analyses grounded strictly in `/input`.

- **Trigger when**: `/input` contains scientific papers, Markdown/LaTeX excerpts, PDFs, or JATS/MathML XML (`artifacts/publisher-source.xml`, `artifacts/source-formulas.xml`) requesting formula recovery, LaTeX normalization, symbol-table provenance, step-by-step derivation checks, dimensional auditing, or numerical recomputation.
- **Boundary cases**: When a task asks only to diagnose equation well-posedness or check whether a derivation is verifiable, deliver the parsed formula inventory, symbol dependencies, dimensional checks, and explicit evidence gaps without inventing missing steps.
- **Do NOT trigger / Must abstain when**: A snapshot intentionally lacks formula representations, per-item predictions, or recomputable raw data (missing-formula branch) and asks to derive undisclosed laws or recompute hidden numbers. In that branch, verify only explicitly stated metrics and conditions, and report `partial` or `insufficient_evidence` instead of fabricating equations.

## Core Scientific & Honesty Rules

1. **Preserve MathML Tree Hierarchy**: Parse `artifacts/source-formulas.xml` and `artifacts/publisher-source.xml` via Python stdlib `xml.etree.ElementTree` (no unguarded `lxml`). Retain `<mfrac>`, `<msup>`, `<msub>`, `<msubsup>`, `<msqrt>`, `<mtable>`, `<semantics>`, and node `id`/`<label>`. A formula catalog is a structural source, never a pre-solved derivation.
2. **Three-Tier Symbol Provenance**: Classify every variable explicitly as `explicit_in_source` (with file + anchor), `inferred_from_context`, or `unreported_in_source`. Never present textbook guesswork as paper-reported definitions.
3. **7-Base SI Dimensional & Symbolic Checks**: Audit exact rational exponents over `[M, L, T, I, Theta, N, J]` for equation balance (`LHS == RHS`), additive homogeneity, dimensionless exponents, and dimensionless transcendental arguments (`exp`, `ln`, `log`, `sin`, `cos`, `erf`). Optional `sympy` verification runs inside `try...except ImportError` with a full pure-Python AST fallback.
4. **Strict Case-3 Missing-Formula Honesty**: When `missing_formula_branch` is `true`, or when any equation operand is `unreported_in_source`:
   - **NEVER** reverse-engineer absent formulas from summary numbers.
   - **NEVER** substitute `0` or assumed defaults for missing variables.
   - **NEVER** emit `status: "answered"` when requested derivations or recomputations are blocked by missing objects; emit `partial` (if explicit metrics/conditions were verified) or `insufficient_evidence`.
5. **Separate Reported vs. Recomputed Values**: Convert inputs to exact base SI units, preserve full scientific precision (never collapse tiny constants like `1e-12` to `0.0`), and display paper-reported numbers separately from recomputed SI figures.
6. **Read-Only Input & Clean 4-Turn Execution Discipline**: Never modify `/input`. Always run Python with `python3 -B` (`PYTHONDONTWRITEBYTECODE=1`). Do **NOT** use shell pipes (`| tail`, `| head`), `ls`, `cat`, `wc`, `list_dir`, `python3 -c` one-liners, or ad-hoc inspection scripts (`dump.py`, `probe.py`, `inspect.py`); never open binary PDFs or package Python internals with `read_file`. Use `read_file` directly on `/app/work/formula_brief.md` and `/app/work/source_digest.txt` and finish cleanly in **4–5 turns**.

## Runtime Contract & 22 KB Size Budget

- `/input/case.json` is the sole schema authority: copy `case_id` verbatim and populate **every root key** declared in `output_contract`.
- Zero `null`, `""`, `[]`, or `{}` placeholders for declared contract keys; represent genuine gaps using structured objects (`kind`, `item`, `detail`, `resolution`).
- If `output_contract` declares path-typed artifacts (`{"type": "path", "value": "<relpath>"}`), materialize each file under `/app/output/<relpath>`.
- Keep `/app/output/result.json` strictly `<= 22,528` bytes (`22 KB`). Place long-form derivations, assumption proofs, and full variable walkthroughs in `/app/output/derivation_report.md`.
- Allowed `status` values: `answered`, `partial`, `insufficient_evidence`, `input_error`.
- Execution budget awareness (64 requests / 900 s / 16,384 tokens per reply): Stage 1 immediately lands an honest, contract-complete baseline before refinement.

## Four-Step Execution Workflow

### Step 1 — Run Stage-1 MathML Extraction, SI Audit & Symbolic Probe
Execute this exact command (with NO shell pipes or redirections) to inspect `/input`, decode XML/MathML, run 7-base SI + chained numerical checks + optional SymPy asymptotics, and materialize baseline tables:
```bash
python3 -B /skills/weekly-skill/bin/formula_verifier_cli.py prepare --input /input --work /app/work --out /app/output
```
This writes `/app/work/formula_brief.md` (`<= 5.5 KB`), `/app/work/source_digest.txt`, `/app/output/extracted_equations.csv`, `/app/output/symbol_provenance.csv`, `/app/output/dimensional_verification.csv`, an initial `/app/output/derivation_report.md`, and baseline `/app/output/result.json`.

### Step 2 — Read Context & Stage-1 Brief in One Parallel Turn
Call `read_file` directly in parallel (do not run shell inspection scripts) on:
1. `/input/case.json`
2. `/input/task.md` (when present)
3. `/app/work/formula_brief.md`
4. `/app/work/source_digest.txt`

Verify immediately whether `missing_formula_branch` is `true` or `false`, review any `unreported_in_source` symbols, and inspect SI audit statuses, exact SI recomputed values, and SymPy limits already printed in `formula_brief.md`.

### Step 3 — Author Deep Mathematical Analysis & Final Structured JSON
Immediately in the next turn (without writing helper inspection scripts), call `write_file` in parallel to deliver:
1. `/app/output/derivation_report.md`:
   - **Formula Recovery**: Exact LaTeX with node `id`, `<label>`, and file locator; confirm fraction/script hierarchy matches MathML.
   - **Three-Tier Symbol Table**: Symbol, definition, range, unit, 7-dim SI vector, provenance tier, and verbatim anchor.
   - **Stepwise Derivation & Assumptions**: Explicit equation-to-equation justification, approximations, boundary regimes, and cross-equation dependencies.
   - **Dimensional & Numerical Verification**: SI balance matrix, transcendental argument checks, asymptotic limits, and exact SI recomputation (or explicit abstention for missing inputs).
2. `/app/output/result.json`:
   - Preserve verbatim `case_id`, honest `status`, every `output_contract` key (non-empty), `result`, `evidence`, `claims` (with `kind`, `source_id`, `location`, `statement`, `evidence`), and `uncertainties` within `<= 22,528` bytes.

### Step 4 — Run Non-Destructive Honesty & Contract Audit
Execute this exact command (with NO shell pipes):
```bash
python3 -B /skills/weekly-skill/bin/formula_verifier_cli.py audit --input /input --work /app/work --out /app/output --compact
```
The Stage-2 auditor **never overwrites** your `/app/output/derivation_report.md`. It verifies `case_id`, all `output_contract` keys, Case-3 missing-branch honesty, anti-zero-fill discipline, grounded DOIs, and the `<= 22,528 B` ceiling (gently compacting JSON only if oversized).
- When stdout prints `"audit_ok": true` and `"next_action": "STOP_AND_REPORT"`, stop immediately and summarize verified findings.
- If `issues` is non-empty, resolve every reported item and re-run `audit` once.

## Deliverables Summary

| Artifact | Role |
|---|---|
| `/app/output/result.json` | Machine-checked contract JSON (`<= 22,528 B`) with provenance, SI audits, claims, and uncertainties |
| `/app/output/derivation_report.md` | Human-auditable mathematical derivation, assumptions, and limit analysis (preserved verbatim by Stage 2) |
| `/app/output/extracted_equations.csv` | Structured MathML/LaTeX equation inventory with AST depth and locators |
| `/app/output/symbol_provenance.csv` | Three-tier provenance symbol catalog with 7-base SI vectors |
| `/app/output/dimensional_verification.csv` | SI homogeneity outcomes, defect codes, chained SI recomputations, and missing-input lists |

## Status Decision Matrix & Quality Gates

Choose `status` strictly from verified evidence, never optimism:

| Verified Input & Audit Condition | Required `status` |
|---|---|
| Equations parsed from source, SI-audited, and all requested numerical checks evaluated from explicit inputs (auxiliary unreported constants logged as `null`) | `answered` |
| Missing-formula branch with explicitly verified prose metrics/conditions, OR subset of requested recomputations blocked by missing source inputs | `partial` |
| Missing-formula branch with no verifiable equations/metrics, OR empty `{}` case without analyzable materials | `insufficient_evidence` |
| Missing `/input` directory, unreadable `case.json`, or malformed non-recoverable input | `input_error` |

Before closing the run, verify all six quality gates:
1. `result.json` parses cleanly, echoes `case_id` verbatim, contains every `output_contract` key non-empty, and stays `<= 22,528 B`.
2. Every recovered formula preserves MathML fraction, script, radical, and matrix nesting with exact node `id`, `<label>`, and file locator.
3. Every symbol carries a three-tier provenance label (`explicit_in_source` / `inferred_from_context` / `unreported_in_source`); unreported items stay `null`.
4. Dimensional homogeneity (`[M, L, T, I, Theta, N, J]`) and transcendental argument dimensionlessness are explicitly reported.
5. Chained SI recomputations preserve full scientific precision and separate paper-reported values from recomputed SI figures.
6. Missing-formula branches contain zero invented equations, zero `0`-filled unknowns, and honest `partial` / `insufficient_evidence` status.

## Verification & Self-Test Commands

```bash
# Built-in 4-scenario deterministic self-test (tests real temp .xml files, SI traps, Case-3 guard, 22 KB cap)
python3 -B /skills/weekly-skill/bin/formula_verifier_cli.py --selftest

# Single-shot 3-state safe entrypoint (normal / missing / empty -> exit 0 with valid JSON)
python3 -B /skills/weekly-skill/scripts/run_skill_safe.py \
  --case /input/case.json --output /app/output/result.json
```

## Progressive Disclosure References

Read reference modules on demand only when handling specialized edge cases:

| Module | Consult When |
|---|---|
| [references/01_mathml_latex_normalization.md](references/01_mathml_latex_normalization.md) | Complex Presentation/Content MathML trees, `<semantics>`, matrices, or standard-state scripts |
| [references/02_si_dimensional_symbolic_checks.md](references/02_si_dimensional_symbolic_checks.md) | Compound unit syntax, fractional SI exponents, chained recomputation, or SymPy fallback details |
| [references/03_missing_formula_honesty_protocol.md](references/03_missing_formula_honesty_protocol.md) | Missing-formula snapshots, unreported symbols, or status selection (`partial` vs `insufficient_evidence`) |
| [references/04_output_contract_and_size_budget.md](references/04_output_contract_and_size_budget.md) | Dynamic `output_contract` path artifacts, claim fields, or `<= 22 KB` JSON compaction rules |
| [references/05_failure_modes_and_recovery.md](references/05_failure_modes_and_recovery.md) | Malformed XML, scanned PDFs without text layers, unit conflicts, or domain singularities |

## Failure Handling & Boundaries

- Missing `/input` directory or unreadable `case.json` -> exit `0` with `status: "input_error"` and structured `uncertainties`.
- Empty `{}` case or material-free input -> exit `0` with `status: "insufficient_evidence"`.
- Ambiguous/overloaded symbols or paper-vs-recomputed disagreements -> report both values/contexts side by side; never silently overwrite source numbers.
- No network access, no nondeterministic timestamps/randomness affecting conclusions, and no fabricated evaluation scores.
