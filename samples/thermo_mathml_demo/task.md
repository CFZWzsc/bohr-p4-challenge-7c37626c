# Demo Task: Coupled Thermodynamic MathML Audit

This illustrative demonstration fixture verifies end-to-end formula parsing, dimensional algebra, symbolic asymptotics, and strict provenance honesty.

## Required Deliverables
1. Extract `th-eq1` and `th-eq2` from `artifacts/source-formulas-mathml.txt` and cross-reference prose context in `artifacts/publisher-source-mathml.txt` without flattening fraction or script nesting.
2. Construct a provenance-tagged symbol table distinguishing `explicit_in_source`, `inferred_from_context`, and `unreported_in_source`. Mark `gamma_act` explicitly as `unreported_in_source` (`value: null`); do not invent a value or substitute `0`.
3. Verify exact 7-base SI dimensional homogeneity `[M, L, T, I, Theta, N, J]` for both equations, including verifying that `-\Delta G_r^\circ / (R T)` is strictly dimensionless inside `\exp(...)`.
4. Perform exact SI numerical recomputation of `K_eq` from `th-eq1` (converting `-12.5 kJ/mol` to `-12500 J/mol`) and chained recomputation of `X_eq` from `th-eq2`, plus verify physical asymptotic limits (`K_eq -> 0+`, `K_eq -> +oo`).
5. Deliver `/app/output/derivation_report.md` and `/app/output/result.json` (`<= 22 KB`) covering all `output_contract` fields and matching `case_id` verbatim.
