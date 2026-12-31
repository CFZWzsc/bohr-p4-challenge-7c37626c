# Illustrative Demo Task — Microfluidic Hagen-Poiseuille Verification

1. Recover `hp-eq1`, `hp-eq2`, and `hp-eq3` from `artifacts/source-formulas-mathml.txt` and `artifacts/publisher-source-mathml.txt` while keeping MathML fraction and power hierarchy intact.
2. Build a three-tier provenance symbol table, keeping the unmeasured Navier wall-slip length `beta_s` as `not_reported` (`null`) without zero-filling.
3. Audit 7-base SI dimensional homogeneity `[M, L, T, I, Theta, N, J]` for every equation.
4. Perform chained exact SI recomputation (`R_h` -> `Q` -> `tau_w`) and inspect asymptotic scaling as `R -> 0+` and `L -> +oo`.
5. Keep all evidence quotes verbatim without ellipsis clipping.
