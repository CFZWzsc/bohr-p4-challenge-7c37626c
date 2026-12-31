---
name: equation-dim-audit
description: Offline MathML hierarchy, 7-base SI dimensional calculus, and Turn-1-complete algebraic derivation auditor with given-values-only recomputation and honest missing-formula abstention.
---

# Scientific Formula & Dimensional Derivation Audit (`equation-dim-audit`)

## FAST 4-STEP EXECUTION PROTOCOL (TARGET 5–6 TURNS TOTAL)

### Step 1 — IMMEDIATE FIRST ACTION (`run`)
Run this immediately after reading `SKILL.md` — skip inspecting `/input/*`, `SUBMISSION.md`, `references/*`, or bundle source files (`run` parses all MathML, equations, symbols, tables, and SI units, immediately emitting complete `status="answered"` `/app/output/result.json`, all 8 companion deliverables, and self-sufficient `/app/work/eq4_mml_manifest.md`; `extract` works as an alias):
```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py run --input /input --work /app/work --out /app/output
```

### Step 2 — ONE READ (`/app/work/eq4_mml_manifest.md`)
Read ONLY `/app/work/eq4_mml_manifest.md` (`<= 6,500 B`, untruncated in one call). It has `task_instruction`, `output_contract`, full LaTeX, exact SI recomputation/delta, symbols, verbatim passages, and the copy-ready template below. Skip inspecting Python files, `references/*`, `/input/*`, chunks, or `result.json`.

### Step 3 — TWO SMALL WRITES IN THE SAME TURN (Each `<= 8,500 B`, Hard Max `10,500 B`)
Write **TWO small files in the SAME turn** (each `write_file` call MUST be `<= 8,500 B`, never exceed `10,500 B`; write both once cleanly — never trim once `<= 8,500 B` — and immediately run Step 4 `finalize --autofix` on the next turn!):
1. `/app/work/eq4_enrichment.json` (**structured JSON ONLY, `<= 8,500 B`**): `<= 3` short `derivation_steps`, `<= 3` `assumptions_and_boundaries`, `<= 3` `prose_metric_checks`, `<= 3` `claims`, `<= 3` `uncertainties`, and short exact verbatim clauses `<= 140 chars` (no repeated full paragraphs, no inline markdown essay). `discrepancy_attribution` and `computability_verdict` are free-text (`finalize --autofix` never fails on extra/omitted optional keys). Keep `missing_formula` and `computability_verdict` matching the Turn-1 manifest template, and keep `"contract_answers": {}` for standard keys.
```json
{
  "summary": "Complete-sentence verdict (<= 500 chars) on formula fidelity, SI checks, recomputation, and gaps.",
  "missing_formula": false,
  "computability_verdict": "fully_computable_verified",
  "equation_audits": [
    {
      "formula_id": "eq-1",
      "locator": "artifacts/source-formulas.xml#eq-1",
      "mathml_structure_verified": true,
      "canonical_latex": "R_h = \\frac{8 \\mu L}{\\pi R^4}",
      "structural_notes": "Preserves nested MathML hierarchy.",
      "derivation_steps": ["Step 1: ...", "Step 2: ..."],
      "assumptions_and_boundaries": ["steady laminar flow", "no-slip boundary"],
      "dimensional_verdict": "homogeneous_pass",
      "computability_status": "recomputed",
      "recomputed_value_si": "9.065465559e+12 Pa*s/m^3",
      "paper_reported_value": "not_reported",
      "discrepancy_attribution": "consistent",
      "missing_inputs": [],
      "verbatim_quote": "short exact clause <= 140 chars with zero ellipsis"
    }
  ],
  "symbol_validations": [
    {"symbol": "mu", "meaning": "Dynamic viscosity", "si_unit": "mPa*s", "given_value_or_missing": "0.89 mPa*s", "audit_note": "8.9e-4 Pa*s; missing stays null."}
  ],
  "prose_metric_checks": [
    {"metric": "k_tst", "reported_value": "0.5418 s^-1", "conditions": "300 K", "locator": "paper.md#P002", "verbatim_quote": "short exact clause <= 140 chars"}
  ],
  "claims": [
    {"kind": "reported", "source_id": "eq-1", "location": "...", "statement": "...", "evidence": [{"source_id": "eq-1", "location": "...", "quote": "short exact clause <= 140 chars"}]}
  ],
  "uncertainties": [
    {"kind": "missing_parameter", "item": "beta_s", "detail": "Complete-sentence gap.", "resolution": "Retained as null without zero-filling."}
  ],
  "contract_answers": {}
}
```
2. `/app/work/eq4_derivation_notes.md` (**concise Markdown derivation & limits addendum, `<= 3,500 B`**): stepwise derivation, scoped symbol-unit checks, `0+`/`+oo` limits, and recomputation attribution — stitched automatically into `/app/output/derivation_report.md`.

### Step 4 — FINALIZE & STOP IMMEDIATELY (`finalize --autofix`)
```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py finalize --autofix --input /input --work /app/work --out /app/output
```
Merges `/app/work/eq4_enrichment.json` against Turn-1 MathML/SI engines, replaces noisy regex rows with verified `prose_metric_checks`, blocks fabricated formulas, zero-fills, bad quotes, and ungrounded DOIs, stitches `/app/work/eq4_derivation_notes.md` into `/app/output/derivation_report.md`, and writes `/app/output/result.json` (`status="answered"`, `100..19,000 B`, Byte-0 non-null contract keys). If enrichment is absent, empty, or malformed, Turn-1's complete `status="answered"` deliverables stay 100% intact with exit `0`.

When stdout prints `"contract_verified": true`, `"all_8_companions_written": true`, and `"next_action"` starting with `"DONE_STOP_NOW"`, **STOP IMMEDIATELY** and return your concise final answer with zero follow-up tool calls.

## Honesty Discipline & Analytical Guarantees

- **Lossless MathML**: Parses `<math>`, `<mfrac>`, `<msup>`, `<msub>`, `<msubsup>`, `<msqrt>`, `<mroot>`, `<mtable>`, `<mover>`, `<munder>`, `<munderover>` via stdlib `ElementTree`, isolating standard-state superscripts (`°`, `⊖`, `‡`, `†`, `'`, `*`) and writing 7-gate MathML 4.0 `<semantics>`.
- **7-Base SI & Closure**: Verifies rational `[M,L,T,I,Theta,N,J]` (`DimVec`) across all 5 laws (`LHS_RHS_DIM_MISMATCH`, `ADDITIVE_DIM_MISMATCH`, `NON_DIMENSIONLESS_EXPONENT`, `SYMBOLIC_EXPONENT_ON_DIMENSIONED_BASE`, `TRANSCENDENTAL_ARG_NOT_DIMENSIONLESS`). Recompute strictly from `/input` values (plus exact SI 2019 constants). Absent formulas/operands stay `missing_formula` / `not_computable` (`value: null`, `given_value_or_missing: "missing"`) — never invent formulas or substitute `0`.
- **Missing-Formula & Hygiene**: Set `missing_formula: true` strictly when 0 equations exist AND formula derivation/recomputation is requested (`insufficient_evidence_or_partial`); on general 0-equation prose reading tasks, keep `missing_formula: false` and `prose_reading_answered_zero_equations_si_units_audited`. Keep `/input` read-only, use `-B -X utf8`, ground quotes as exact substrings with zero `"..."`/`"…"`, cite only `/input` DOIs, exclude template JSONs, keep `/app/work` names out of `/app/output/*`, and end `summary`/`uncertainties` on complete sentences.

## Deliverables (`/app/output/`)
- `result.json` (`status="answered"`, `100..19,000 B`, Byte-0 non-null contract keys, synced `quality.*`)
- `derivation_report.md`, `extracted_equations.csv`, `symbol_provenance.csv`, `dimensional_verification.csv`, `mathml_semantics.txt`, `run-review.md`, `anomaly-report.json`, plus any contract `type=="path"` files.

## References
- [references/mml_hierarchy_spec.md](references/mml_hierarchy_spec.md) | [references/si_algebra_and_limits.md](references/si_algebra_and_limits.md)
- [references/schema_binding_and_overlay.md](references/schema_binding_and_overlay.md) | [references/abstention_and_recovery.md](references/abstention_and_recovery.md)
