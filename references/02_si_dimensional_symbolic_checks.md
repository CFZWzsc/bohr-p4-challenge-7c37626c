# Reference 02 — Seven-Base SI Dimensional & Symbolic Verification

## 1. Exact Rational SI Dimension Vectors
Every physical unit is mapped to an exact 7-tuple of `fractions.Fraction` exponents over the SI base basis:

`[M, L, T, I, Theta, N, J]` = `[kg, m, s, A, K, mol, cd]`

Using exact rationals (`Fraction`) avoids floating-point drift on fractional powers such as square roots (`L^(1/2) T^(-1/2)`). Examples:
- Energy (`J`, `kJ`, `eV`, `cal`): `[1, 2, -2, 0, 0, 0, 0]` (`M L^2 T^-2`)
- Molar energy (`J/mol`, `kJ/mol`): `[1, 2, -2, 0, 0, -1, 0]` (`M L^2 T^-2 N^-1`)
- Molar gas constant (`J/(mol*K)`): `[1, 2, -2, 0, -1, -1, 0]` (`M L^2 T^-2 Theta^-1 N^-1`)
- Dynamic viscosity (`Pa*s`, `mPa*s`): `[1, -1, -1, 0, 0, 0, 0]` (`M L^-1 T^-1`)
- Diffusivity (`m^2/s`): `[0, 2, -1, 0, 0, 0, 0]` (`L^2 T^-1`)
- Dimensionless (`1`, `rad`, `%`): `[0, 0, 0, 0, 0, 0, 0]`

## 2. Five Dimensional Consistency Invariants
Walking the recursive expression AST bottom-up enforces five physical laws:
1. **Equation balance (`lhs_rhs_dimension_mismatch`)**: `dim(LHS) == dim(RHS)`; if mismatched, report the exact discrepancy ratio `dim(LHS) / dim(RHS)`.
2. **Additive homogeneity (`additive_dimension_conflict`)**: Every `+` and `-` operand pair must share identical SI vectors.
3. **Dimensionless exponents (`non_dimensionless_exponent`)**: The exponent in `a ** b` must have vector `[0, 0, 0, 0, 0, 0, 0]`.
4. **Rational powers on dimensioned bases (`symbolic_exponent_on_dimensioned_base`)**: Dimensioned bases may only be raised to constant rational exponents (e.g., `L^2`, `T^(-1/2)`), unless base itself is dimensionless.
5. **Dimensionless transcendental arguments (`dimensioned_transcendental_arg`)**: Arguments of `exp`, `ln`, `log`, `log10`, `sin`, `cos`, `tan`, `sinh`, `cosh`, `tanh`, `asin`, `acos`, `atan`, and `erf` must be strictly dimensionless.

## 3. Strict SI Numerical Recomputation & Topological Chaining
- Convert every reported numerical value to base SI using exact unit scale factors (e.g., `kJ/mol -> * 1000 J/mol`, `um -> * 1e-6 m`, `degC -> + 273.15 K` for absolute temperatures).
- **Zero-fill prohibition**: If any symbol appearing in the RHS has `value is None` or `provenance_tier == "unreported_in_source"`, abort numerical evaluation for that equation and record `numeric_status = "blocked_missing_inputs"` with the exact list of missing symbols.
- **Coupled equation chaining**: When equation A evaluates an intermediate symbol `Y` purely from explicit source values and equation B depends on `Y`, propagate `Y` cleanly and record `chained_dependencies = ["Y<-eqA"]`.
- **Precision formatting**: Never round tiny physical quantities (such as `8.73e-12 m^2/s` or `1.38e-23 J/K`) to `0.0`; preserve scientific notation with at least 8 significant digits.
- **Paper-vs-recomputed separation**: When the paper reports a target value alongside inputs, display `paper_reported_si` and `recomputed_si` in distinct columns together with relative discrepancy.

## 4. Optional SymPy Symbolic Bridge
`sympy` is always imported inside `try...except ImportError`. When available, the engine runs canonical `simplify(...)` and probes physical asymptotic limits (`var -> 0+` and `var -> +oo`) on positive parameters. When `sympy` is unavailable, all dimensional algebra and numerical checks execute natively via the pure-Python AST engine.
