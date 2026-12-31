# 7-Base SI Dimensional Algebra, Pratt Parsing, and Asymptotic Checks

## 1. Rational SI Basis Vector (`DimVec`)

`scripts/eqlib/si_pratt.py` models physical dimensions as an immutable 7-tuple of `fractions.Fraction` exponents over the International System of Units base set:

`[M (kg), L (m), T (s), I (A), Theta (K), N (mol), J (cd)]`

Vector operations map directly to exact rational arithmetic:
- Product (`u * v`): component-wise addition of rational exponents
- Quotient (`u / v`): component-wise subtraction of rational exponents
- Power (`u ** q`): scalar multiplication by rational exponent `q`

Derived units (`N`, `Pa`, `J`, `W`, `V`, `C`, `Ohm`, `Hz`, `L`, `bar`, `atm`, `eV`, `cal`, `min`, `h`, `degC`, `M`, `Da`, `Angstrom`, `cP`) and SI metric prefixes (`f`, `p`, `n`, `u`/`µ`, `m`, `c`, `d`, `k`, `M`, `G`, `T`) are parsed via the Pratt unit grammar. Absolute Celsius values apply the affine offset `T_K = T_degC + 273.15` while noting temperature-difference caveats in the report.

## 2. Five Mandatory Dimensional Laws

Every parsed equation AST (`NumLit`, `SymRef`, `UnaryExpr`, `BinaryExpr`, `CallExpr`) is checked against five hard constraints:

| Code | Physical Constraint Violated | Runtime Action |
|---|---|---|
| `LHS_RHS_DIM_MISMATCH` | LHS and RHS `DimVec` differ | Record mismatch ratio `LHS / RHS`; block substitution (`not_computable`) |
| `ADDITIVE_DIM_MISMATCH` | Operands of `+` or `-` carry unequal `DimVec` | Flag equation `inhomogeneous_fail` |
| `NON_DIMENSIONLESS_EXPONENT` | Power exponent is not `[0,0,0,0,0,0,0]` | Flag equation `inhomogeneous_fail` |
| `SYMBOLIC_EXPONENT_ON_DIMENSIONED_BASE` | Dimensioned base raised to symbolic variable | Flag equation `inhomogeneous_fail` |
| `TRANSCENDENTAL_ARG_NOT_DIMENSIONLESS` | Argument to `exp/ln/log/sin/cos/tan/sinh/cosh/tanh/erf` is not dimensionless | Flag equation `inhomogeneous_fail` |

Equations referencing symbols without known units are marked `undetermined_missing_unit` rather than guessing dimensions.

## 3. Strict Given-Values-Only Chained Recomputation & Limiting Regimes

- Equations evaluate in topological dependency order: when a downstream equation consumes a quantity solved on an upstream LHS, the exact SI intermediate propagates downstream with `chained_dependencies` recorded.
- Missing operands NEVER default to `0`; the equation records `computability_flag: "not_computable"` and `numeric_status: "blocked_missing_inputs"` alongside the exact `missing_inputs` list.
- Domain singularities (`ZeroDivisionError`, `log(<=0)`, `sqrt(<0)`, overflow) emit `domain_singularity:<reason>` without crashing.
- Exact SI values preserve full scientific notation (`>= 9` significant figures) so small quantities (`1e-12`) never collapse to `0.0`, and paper-reported values are kept separate from recomputed SI numbers.
- Each equation runs 2–3 limiting-case checks (`x -> 0+` and `x -> +oo`) via guarded `sympy` (`try...except ImportError`) with a deterministic pure-Python geometric scaling fallback.
