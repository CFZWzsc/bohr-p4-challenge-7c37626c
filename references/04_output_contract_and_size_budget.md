# Reference 04 — Output Contract Binding & 22 KB Size Budget

## 1. Dynamic `/input/case.json` Contract Authority
`/input/case.json` is the sole authority for the required schema of `/app/output/result.json`:
- Read `case_id` verbatim and echo it unchanged in `result.json`.
- Inspect every root key listed in `output_contract`. Never drop declared keys and never leave any declared key as `null`, `""`, `[]`, or `{}`.
- If a contract entry specifies a path deliverable (`{"type": "path", "value": "<relpath>"}`), materialize the actual file at `/app/output/<relpath>` and store `<relpath>` as the field's value in `result.json`.
- When evidence is absent for a required key, supply a structured gap object (`{"kind": ..., "item": ..., "detail": ..., "resolution": ...}`) instead of an empty placeholder.

## 2. Deliverable Split: Compact JSON vs. Deep Markdown Report
Keep machine-verifiable structured outputs separate from long-form mathematical prose:
| Output File | Purpose | Budget |
|---|---|---|
| `/app/output/result.json` | Machine-checked contract keys, equation summaries, SI audit codes, exact SI values, claims with locators, uncertainties | **`<= 22,528 B` (22 KB hard cap)** |
| `/app/output/derivation_report.md` | Full step-by-step derivation, physical assumptions, boundary conditions, dimensional tables, and limitation notes | Unbounded clean Markdown |
| `/app/output/extracted_equations.csv` | Tabular MathML/LaTeX equation catalog with AST depth & locators | Tabular UTF-8 |
| `/app/output/symbol_provenance.csv` | 3-tier symbol provenance table with 7-base SI vectors | Tabular UTF-8 |
| `/app/output/dimensional_verification.csv` | SI homogeneity status, issues, exact SI recomputations, chained dependencies | Tabular UTF-8 |

## 3. Non-Destructive Stage-2 Verification & Compaction Hierarchy
Running `bin/formula_verifier_cli.py audit --input /input --work /app/work --out /app/output --compact` verifies deliverables without ever overwriting agent-authored `/app/output/derivation_report.md`.

If `result.json` exceeds `22,528` bytes:
1. Switch JSON serialization from indented (`indent=2`) to compact (`separators=(",", ":")`).
2. Progressively truncate overly long nested narrative/quote strings (`420 -> 240 -> 140 -> 80` chars) while preserving all top-level contract keys, `case_id`, `status`, `formula_id`, `locator`, `si_status`, and `numeric_status`.
3. Cap overly long nested secondary lists (`15 -> 8 -> 4` items) only if still above `22,528` bytes.

## 4. Claim & Evidence Structure
Each item in `claims` should include:
- `kind`: e.g. `formula_verification`, `dimensional_audit`, `numeric_recomputation`, `honesty_abstention`
- `source_id`: exact formula node ID or passage/metric ID
- `location`: file path + anchor (`artifacts/source-formulas.xml#eq1`)
- `statement`: crisp factual assertion matching the verified calculation or boundary
- `evidence`: verbatim LaTeX snippet or source quote verifiable in `/input`
