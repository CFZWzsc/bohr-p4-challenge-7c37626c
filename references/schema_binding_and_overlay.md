# 3-Step Contract Binding, Enrichment Schemas, and Byte Budgets

## 1. Input Topology Discovery

`/skills/weekly-skill/scripts/run_skill.py` resolves the runtime case descriptor across four topologies without manual path probing:
1. `--input /input` containing `/input/case.json`
2. `--input /input` containing `/input/input.json`
3. `--input <root>` containing nested `<subdir>/case.json` or `<subdir>/input.json`
4. `--case <file>` pointing directly to a JSON descriptor (using its parent directory for sibling materials)

`--out` and `--output` accept either a directory path (`/app/output`) or a direct JSON file path (`/app/output/result.json`).

## 2. Dynamic `output_contract` Resolution & Priority Alias Map

`output_contract` may arrive as a `dict` (`key -> description`), a `dict` containing path specs (`{"type": "path", "value": "<relpath>"}`), or a `list` of strings/objects (`name` / `key` / `field`). Path-typed contracts materialize `/app/output/<relpath>` automatically, and Turn 4 guarantees 100% non-null declared contract root keys at byte 0 of `/app/output/result.json`.

Composite keys match before broad substrings so semantics never collide:
- `provenance_and_changes`, `render_and_version_log` -> `change_log`
- `editable_source` -> `editable_sources`
- `page_evidence_map`, `content_map`, `evidence_map` -> `evidence_map`
- `compliance_check`, `export_check` -> `compliance_checks`
- `answer_status`, `status`, `state` -> synchronized `status`
- `status_reason` -> `status_reason`
- `case_id`, `case_identifiers` -> verbatim `case_id`
- `unanswered`, `unanswered_parts` -> `unanswered`
- `exception`, `uncertain`, `limit`, `conflict`, `human_review`, `gap` -> `uncertainties`
- `formula`, `equation` / `symbol`, `variable` / `dimension`, `recomput`, `verif` -> domain payloads
- `evidence`, `anchor`, `locator`, `sources`, `provenance` -> verbatim `evidence`
- `claim`, `assertion`, `conclusion`, `finding` -> anchored `claims`
- `deliverable`, `report`, `manuscript`, `latex`, `result` -> structured `result`

## 3. Step-1, Step-2, and Step-3 Byte Budgets

| File | Stage | Budget | Role |
|---|---|---|---|
| `/app/work/eq4_mml_manifest.md` | Step 1 (`run` / `extract`) | `<= 6,500 B` | Self-sufficient digest (full LaTeX, task, symbols, quotes & copy-ready template) |
| `/app/work/eq4_math_ctx.json` | Step 1 (`run` / `extract`) | internal | Deterministic state for Step-3 cross-checks |
| `/app/work/eq4_baseline_result.json` | Step 1 (`run` / `extract`) | internal | Clean Turn-1 baseline snapshot for idempotent, lossless finalize |
| `/app/work/eq4_enrichment.json` | Step 3 (structured JSON only) | `<= 8,500 B` | Concise structured derivation audit & `prose_metric_checks` (short clauses `<= 140 chars`) |
| `/app/work/eq4_derivation_notes.md` | Step 3 (Markdown addendum) | `<= 3,500 B` | Concise derivation & limits addendum stitched into `/app/output/derivation_report.md` |
| `/app/output/result.json` | Step 1 & Step 3 (`finalize --autofix`) | `100..19,000 B` | Minified `status="answered"` contract payload |

Step 3 (`finalize --autofix`) merges valid `/app/work/eq4_enrichment.json` non-destructively:
- Missing, empty, or malformed enrichment files preserve Turn-1's complete `status="answered"` `result.json` and all companion files losslessly with exit `0`.
- String values aimed at structured dict/list contract slots never overwrite the container; commentary attaches safely inside the structure.
- `result.json` stays minified (`separators=(",", ":")`) within `<= 19,000 B` using word-boundary clipping with zero `"..."` ellipsis characters.
