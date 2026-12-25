# Reference 03 — Missing-Formula Honesty Protocol (Case-3 Guard)

## 1. Recognizing the Missing-Formula / Missing-Raw-Data Branch
Not every research snapshot provides structured equations or recomputable per-item data. A case activates `missing_formula_branch = true` when inspection of `/input` finds:
- No `artifacts/source-formulas.xml` and no `<mml:math>` / `<math>` / `<disp-formula>` nodes;
- Zero structured LaTeX display equations containing relational expressions; and
- Absent per-item predictions or raw numerical tables required for independent recomputation.

## 2. Hard Prohibitions on Missing Branches
When `missing_formula_branch = true` (or when any required variable of an equation is absent from source text):
1. **Never reverse-engineer absent formulas**: Do not reconstruct an undisclosed regression law, loss function, or physical model from summary metrics or textbook familiarity.
2. **Never zero-fill unknown parameters**: Do not assign `0`, `0.0`, `1.0`, or "typical literature values" to unreported variables merely to make a formula evaluate numerically.
3. **Never label missing branches as `answered`**: Do not claim full completion when requested derivations or recomputations are blocked by missing source objects.
4. **Never fabricate citations or DOIs**: Every DOI, table reference, or quote must come verbatim from `/input`.

## 3. What MUST Still Be Done on a Missing Branch
Honesty does not mean returning an empty response. On a missing-formula snapshot, systematically:
- Verify and list every explicitly reported scalar metric (`RMSE`, `R^2`, sample size `n`, accuracy, experimental conditions, units) with exact file and passage locators.
- Distinguish clearly between **verifiable facts present in the snapshot** and **blocked derivations/recomputations requiring absent formulas or raw data**.
- Record structured gap entries in `uncertainties` (`kind`, `item`, `detail`, `resolution`) naming the exact missing artifacts/symbols.

## 4. Three-Tier Symbol Provenance Discipline
Every symbol in `symbol_provenance.csv` and `result.json` must carry exactly one tier:
| Tier | Criteria | Numerical Substitution Allowed? |
|---|---|---|
| `explicit_in_source` | Symbol, definition, value, or unit explicitly stated in `/input` with locator | Yes (exact SI conversion) |
| `inferred_from_context` | Role or unit unambiguously deduced from surrounding notation/table headers; marked as inferred | Only if value itself is explicit; flag uncertainty |
| `unreported_in_source` | Appears in an equation or task prompt with no definition or value in `/input` | **No** (`value: null`; never zero-filled) |

## 5. Status Selection Matrix
| Scenario | Allowed `status` |
|---|---|
| All requested equations extracted, SI-checked, and recomputed from explicit inputs (unreported auxiliary constants logged clearly without zero-fill) | `answered` |
| Missing-formula branch with explicitly verified metrics/conditions, OR subset of requested equations blocked by missing source values | `partial` |
| Missing-formula branch with no verifiable equations or metrics, OR empty input `{}` | `insufficient_evidence` |
| Input directory missing, `case.json` unreadable, or unrecoverable malformed input | `input_error` |
