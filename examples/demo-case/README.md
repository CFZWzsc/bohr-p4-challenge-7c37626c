# Offline Illustrative Fixture (Microfluidic Poiseuille Flow)

This synthetic example demonstrates the `equation-dim-audit` Wave-4.5 Turn-1-Complete 3-Step interface offline. It is strictly an illustrative fixture and does not represent formal benchmark evaluation cases or precomputed test answers.

## Step 1 — Standalone Turn-1 Complete Baseline (`run`)

```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py run --input examples/demo-case --work /tmp/demo_work --out /tmp/demo_out
```

Inspect `/tmp/demo_work/eq4_mml_manifest.md` (`<= 6,500 B`), then write `/tmp/demo_work/eq4_enrichment.json` (`<= 8,500 B`, structured JSON only) and `/tmp/demo_work/eq4_derivation_notes.md` (`<= 3,500 B`) in the same turn.

## Step 3 — Lossless Finalize & Merge (`finalize --autofix`)

```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py finalize --autofix --input examples/demo-case --work /tmp/demo_work --out /tmp/demo_out
```

## Expected Behavior

- Step 1 immediately emits complete `/tmp/demo_out/result.json` (`status: "answered"`, `100..19,000 B`, all `output_contract` keys non-null at byte 0), all companion deliverables (`derivation_report.md`, `run-review.md`, `anomaly-report.json`, `mathml_semantics.txt`, and CSV ledgers), plus self-sufficient `<= 6,500 B` manifest.
- Step 3 merges valid `/tmp/demo_work/eq4_enrichment.json` (or preserves Turn-1 deliverables losslessly when enrichment is absent, empty, or malformed) and prints `"next_action":"DONE_STOP_NOW"`.
- Computes chained SI values: `R_h = 9.065465559e+12 Pa*s/m^3`, `Q = 1.323704771e-09 m^3/s`, `tau_w = 1.200000000e+01 Pa`.
- Retains `beta_s` as `not_reported` (`value: null`, `given_value_or_missing: "missing"`, never zero-filled).
