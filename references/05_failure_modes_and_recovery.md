# Reference 05 — Failure Modes, Edge Cases & Recovery

## 1. XML & Document Parsing Failures
| Failure Mode | Detection | Safe Recovery |
|---|---|---|
| Undeclared HTML entities (`&nbsp;`, `&minus;`, `&alpha;`) in publisher XML | `ET.ParseError` on raw text | Pre-translate known named entities to Unicode and strip `<!DOCTYPE>` before parsing |
| Multi-root XML fragment | `ET.ParseError` at second root tag | Wrap payload inside synthetic `<root>...</root>` container |
| Severely malformed XML | Second `ET.ParseError` | Log `parse_warning` in `uncertainties` and fall back to LaTeX/prose extractor |
| Scanned image-only PDF with no text layer | `fitz`, `pypdf`, and stdlib FlateDecode all return empty | Log warning; use platform OCR/render tools if available and mark OCR output as inferred; otherwise report `insufficient_evidence` |

## 2. Symbolic, Unit & Numerical Edge Cases
| Failure Mode | Detection | Safe Recovery |
|---|---|---|
| `sympy` not installed in environment | `ImportError` inside guarded import block | Pure-Python recursive-descent AST engine runs full 7-base SI and exact numerical evaluation with zero crashes |
| Unknown or custom unit string | `SIUnitParser.parse()` returns `ok=False` | Mark symbol `si_label = "unknown"`, set equation `si_status = "incomplete_units"`, log in `uncertainties` |
| Celsius temperature (`degC` / `°C`) | Affine temperature check in `SIUnitParser` | Apply `+ 273.15` Kelvin shift for absolute temperature; note affine offset in report if used as temperature difference `\Delta T` |
| Division by zero, `log(<=0)`, `sqrt(<0)`, overflow | Runtime guard in `_eval_numeric_strict` | Catch cleanly, set `numeric_status = "domain_singularity:<reason>"`, never crash |
| Overloaded symbol with two meanings across sections | Duplicate assignment or conflicting units | Record both definitions/contexts in `ambiguity_notes` and `uncertainties`; never silently pick one |
| Discrepancy between paper-reported and recomputed value | `relative_discrepancy > 1e-3` | Present both `paper_reported_si` and `recomputed_si` side by side with unit assumptions; never overwrite the paper's figure |

## 3. Three-State Execution Guarantee (`normal` / `missing` / `empty`)
Both `bin/formula_verifier_cli.py` and `scripts/run_skill_safe.py` guarantee exit code `0` and valid JSON output under all three operational states:
- **Normal**: Full Stage-1 extraction, 7-base SI checks, symbolic/numeric evaluation, and dynamic contract binding.
- **Missing input path**: Emits valid JSON with `status: "input_error"` and structured `missing_input` uncertainty.
- **Empty `{}` or material-free case**: Emits valid JSON with `status: "insufficient_evidence"` and structured `missing_formula_branch` uncertainty.

## 4. Resource & Context Discipline
- Never read raw binary PDFs or package Python source files directly with `read_file`; rely on Stage-1 outputs (`/app/work/formula_brief.md` and `/app/work/source_digest.txt`).
- Always invoke Python with `python3 -B` (and `PYTHONDONTWRITEBYTECODE=1`) to prevent `__pycache__` artifacts.
- If execution budget is nearly exhausted, save honest partial results immediately and run `audit --compact` rather than risking an incomplete crash.
