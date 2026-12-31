# Missing-Formula Abstention, Quote Verifiability, and Error Recovery

## 1. Three-Tier Symbol Provenance

Every variable tracked in `symbol_provenance.csv` and `result.json` carries explicit provenance and value status fields:
- `provenance_tier`:
  - `reported_in_text`: explicitly defined or measured in `/input` (case JSON, parameter table, or prose) with file/node locator and verbatim quote
  - `context_inferred`: exact SI 2019 defining constants (unambiguous tokens only) or LHS quantities derived exclusively from verified RHS operands
  - `not_reported`: symbol referenced by the equations or task with no explicit source value; `value` remains `null` and `given_value_or_missing` remains `"missing"`
- `value_origin`: `reported_in_text`, `derived_recomputed`, `exact_codata_si_constant`, or `not_reported`

Prose-only summary metrics (such as classification accuracy or sample count) are kept in `reported_metrics` rather than leaking into equation symbol tables. Conflicting values or units for the same symbol across paragraphs or tables are preserved side by side in `ambiguity_notes`.

## 2. Missing-Formula Snapshot Abstention Protocol

When an input snapshot requests equation parsing, symbolic derivation, or formula recomputation while supplying zero MathML/LaTeX equations and no recomputable raw tables, `missing_formula` activates:
1. Verify only metrics, units, and experimental conditions stated verbatim in the prose.
2. Mark `result.missing_formula = true`, `result.computability_status = "missing_formula"`, and `result.derivation_recomputation_verdict = "insufficient_evidence_or_partial"` while documenting the missing-formula abstention prominently in `uncertainties` and `derivation_report.md`.
3. Block any Step-2 enrichment attempt to inject fabricated equations or substitute `0` for `not_reported` symbols.
4. Emit `status: "answered"` immediately in Step 1 (`run`) and preserve it in Step 3 (`finalize --autofix`), confirming the audit completed honestly with explicit abstention flags intact.

## 3. Verbatim Quote, DOI, and Residue Hygiene Discipline

- Every `quote` string in `evidence` and `claims` is verified as a contiguous whitespace-normalized substring of `/input` text.
- Length clipping stops strictly at word boundaries and never appends `"..."` or `"…"`.
- Unverifiable Step-2 quotes or ungrounded external DOIs are rejected and recorded transparently inside `/app/output/anomaly-report.json`.
- Any absolute host path, `/app/work/*` filename, or legacy scaffold residue is scrubbed prior to writing `result.json` and companion deliverables.

## 4. Fault Tolerance Matrix

| Failure Mode | Deterministic Recovery |
|---|---|
| Missing `/input` directory or unreadable `case.json` | Emit valid minified `result.json` with `status: "input_error"`, exit `0` |
| Empty `{}` case with no readable materials | Emit valid `result.json` with honest `derivation_recomputation_verdict: "insufficient_evidence"`, exit `0` |
| Malformed XML or unescaped named entities | Strip DOCTYPE, decode entities, retry fragment container; log `parse_warning` |
| Scanned image-only PDF (no text layer) | Record `scanned_or_empty_pdf` in `uncertainties` and note OCR requirement |
| Partial symbol/contract dict (missing `definition`) | Use defensive `.get()` defaults; never raise `KeyError` |
| Missing/corrupt Step-2 `eq4_enrichment.json` | Preserve complete Turn-1 `status="answered"` `result.json` and all companion deliverables losslessly with exit `0` |
