"""Exact 7-dimensional SI algebra checker, strict numerical recomputer, and optional SymPy bridge.

All seven SI base dimensions [M, L, T, I, Theta, N, J] are tracked with exact
`fractions.Fraction` exponents. Optional `sympy` support is strictly isolated
inside `try...except ImportError` with full pure-Python AST fallback.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from .xml_mathml_parser import CorpusBundle, FormulaNode, SymbolEntry

try:
    import sympy as _sp  # type: ignore
except ImportError:  # pragma: no cover
    _sp = None

SI_AXIS_NAMES = ("M", "L", "T", "I", "Theta", "N", "J")
TRANSCENDENTAL_FUNCS = {
    "exp", "ln", "log", "log10", "sin", "cos", "tan",
    "sinh", "cosh", "tanh", "asin", "acos", "atan", "erf", "erfc",
}


def format_sci_exact(val: float | None) -> str:
    """Format physical floats without collapsing small numbers (e.g. 8.7e-12) to 0.0."""
    if val is None or not math.isfinite(val):
        return ""
    if val == 0.0:
        return "0"
    mag = abs(val)
    if mag < 1e-3 or mag >= 1e5:
        return f"{val:.8e}"
    return f"{val:.8g}"


@dataclass(frozen=True)
class DimVector:
    """Exact rational exponent vector over [M, L, T, I, Theta, N, J]."""

    exps: tuple[Fraction, Fraction, Fraction, Fraction, Fraction, Fraction, Fraction] = (
        Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0),
    )

    @classmethod
    def from_ints(cls, m: int = 0, l: int = 0, t: int = 0, i: int = 0, th: int = 0, n: int = 0, j: int = 0) -> "DimVector":
        return cls((Fraction(m), Fraction(l), Fraction(t), Fraction(i), Fraction(th), Fraction(n), Fraction(j)))

    def is_dimensionless(self) -> bool:
        return all(x == 0 for x in self.exps)

    def __mul__(self, other: "DimVector") -> "DimVector":
        return DimVector(tuple(a + b for a, b in zip(self.exps, other.exps)))  # type: ignore[arg-type]

    def __truediv__(self, other: "DimVector") -> "DimVector":
        return DimVector(tuple(a - b for a, b in zip(self.exps, other.exps)))  # type: ignore[arg-type]

    def power(self, exp: Fraction) -> "DimVector":
        return DimVector(tuple(a * exp for a in self.exps))  # type: ignore[arg-type]

    def format_si(self) -> str:
        parts: list[str] = []
        for axis, val in zip(SI_AXIS_NAMES, self.exps):
            if val == 0:
                continue
            if val == 1:
                parts.append(axis)
            elif val.denominator == 1:
                parts.append(f"{axis}^{val.numerator}")
            else:
                parts.append(f"{axis}^({val.numerator}/{val.denominator})")
        return " ".join(parts) if parts else "dimensionless"

    def as_float_list(self) -> list[float]:
        return [float(x) for x in self.exps]


DIM_ONE = DimVector.from_ints()

# Base and derived physical units mapped to (DimVector, multiplier_to_base_SI)
_UNIT_CATALOG: dict[str, tuple[DimVector, float]] = {
    # Dimensionless
    "1": (DIM_ONE, 1.0),
    "dimensionless": (DIM_ONE, 1.0),
    "unitless": (DIM_ONE, 1.0),
    "none": (DIM_ONE, 1.0),
    "-": (DIM_ONE, 1.0),
    "rad": (DIM_ONE, 1.0),
    "sr": (DIM_ONE, 1.0),
    "%": (DIM_ONE, 0.01),
    "ppm": (DIM_ONE, 1e-6),
    # Mass
    "kg": (DimVector.from_ints(m=1), 1.0),
    "g": (DimVector.from_ints(m=1), 1e-3),
    "mg": (DimVector.from_ints(m=1), 1e-6),
    "ug": (DimVector.from_ints(m=1), 1e-9),
    "Da": (DimVector.from_ints(m=1), 1.6605390666e-27),
    # Length
    "m": (DimVector.from_ints(l=1), 1.0),
    "km": (DimVector.from_ints(l=1), 1e3),
    "dm": (DimVector.from_ints(l=1), 1e-1),
    "cm": (DimVector.from_ints(l=1), 1e-2),
    "mm": (DimVector.from_ints(l=1), 1e-3),
    "um": (DimVector.from_ints(l=1), 1e-6),
    "nm": (DimVector.from_ints(l=1), 1e-9),
    "pm": (DimVector.from_ints(l=1), 1e-12),
    "A_ang": (DimVector.from_ints(l=1), 1e-10),
    # Volume
    "L": (DimVector.from_ints(l=3), 1e-3),
    "mL": (DimVector.from_ints(l=3), 1e-6),
    "uL": (DimVector.from_ints(l=3), 1e-9),
    # Time
    "s": (DimVector.from_ints(t=1), 1.0),
    "ms": (DimVector.from_ints(t=1), 1e-3),
    "us": (DimVector.from_ints(t=1), 1e-6),
    "ns": (DimVector.from_ints(t=1), 1e-9),
    "ps": (DimVector.from_ints(t=1), 1e-12),
    "min": (DimVector.from_ints(t=1), 60.0),
    "h": (DimVector.from_ints(t=1), 3600.0),
    "hr": (DimVector.from_ints(t=1), 3600.0),
    "day": (DimVector.from_ints(t=1), 86400.0),
    # Current & EM
    "A": (DimVector.from_ints(i=1), 1.0),
    "mA": (DimVector.from_ints(i=1), 1e-3),
    "uA": (DimVector.from_ints(i=1), 1e-6),
    "C": (DimVector.from_ints(t=1, i=1), 1.0),
    "V": (DimVector.from_ints(m=1, l=2, t=-3, i=-1), 1.0),
    "mV": (DimVector.from_ints(m=1, l=2, t=-3, i=-1), 1e-3),
    "kV": (DimVector.from_ints(m=1, l=2, t=-3, i=-1), 1e3),
    "Ohm": (DimVector.from_ints(m=1, l=2, t=-3, i=-2), 1.0),
    "S": (DimVector.from_ints(m=-1, l=-2, t=3, i=2), 1.0),
    "F": (DimVector.from_ints(m=-1, l=-2, t=4, i=2), 1.0),
    "H": (DimVector.from_ints(m=1, l=2, t=-2, i=-2), 1.0),
    "T": (DimVector.from_ints(m=1, t=-2, i=-1), 1.0),
    "Wb": (DimVector.from_ints(m=1, l=2, t=-2, i=-1), 1.0),
    # Temperature, Amount, Luminous Intensity
    "K": (DimVector.from_ints(th=1), 1.0),
    "mol": (DimVector.from_ints(n=1), 1.0),
    "mmol": (DimVector.from_ints(n=1), 1e-3),
    "umol": (DimVector.from_ints(n=1), 1e-6),
    "M": (DimVector.from_ints(l=-3, n=1), 1e3),
    "mM": (DimVector.from_ints(l=-3, n=1), 1.0),
    "uM": (DimVector.from_ints(l=-3, n=1), 1e-3),
    "cd": (DimVector.from_ints(j=1), 1.0),
    # Mechanics, Energy, Pressure, Power, Frequency
    "Hz": (DimVector.from_ints(t=-1), 1.0),
    "kHz": (DimVector.from_ints(t=-1), 1e3),
    "MHz": (DimVector.from_ints(t=-1), 1e6),
    "GHz": (DimVector.from_ints(t=-1), 1e9),
    "N": (DimVector.from_ints(m=1, l=1, t=-2), 1.0),
    "kN": (DimVector.from_ints(m=1, l=1, t=-2), 1e3),
    "mN": (DimVector.from_ints(m=1, l=1, t=-2), 1e-3),
    "Pa": (DimVector.from_ints(m=1, l=-1, t=-2), 1.0),
    "kPa": (DimVector.from_ints(m=1, l=-1, t=-2), 1e3),
    "MPa": (DimVector.from_ints(m=1, l=-1, t=-2), 1e6),
    "GPa": (DimVector.from_ints(m=1, l=-1, t=-2), 1e9),
    "mPa": (DimVector.from_ints(m=1, l=-1, t=-2), 1e-3),
    "bar": (DimVector.from_ints(m=1, l=-1, t=-2), 1e5),
    "atm": (DimVector.from_ints(m=1, l=-1, t=-2), 101325.0),
    "J": (DimVector.from_ints(m=1, l=2, t=-2), 1.0),
    "kJ": (DimVector.from_ints(m=1, l=2, t=-2), 1e3),
    "MJ": (DimVector.from_ints(m=1, l=2, t=-2), 1e6),
    "mJ": (DimVector.from_ints(m=1, l=2, t=-2), 1e-3),
    "cal": (DimVector.from_ints(m=1, l=2, t=-2), 4.184),
    "kcal": (DimVector.from_ints(m=1, l=2, t=-2), 4184.0),
    "eV": (DimVector.from_ints(m=1, l=2, t=-2), 1.602176634e-19),
    "meV": (DimVector.from_ints(m=1, l=2, t=-2), 1.602176634e-22),
    "W": (DimVector.from_ints(m=1, l=2, t=-3), 1.0),
    "kW": (DimVector.from_ints(m=1, l=2, t=-3), 1e3),
    "mW": (DimVector.from_ints(m=1, l=2, t=-3), 1e-3),
}


class SIUnitParser:
    """Recursive-descent compound unit parser returning (DimVector, scale_to_SI, is_celsius, ok)."""

    _TOK_RE = re.compile(r"\*\*|[*/^()]|[-+]?\d+(?:\.\d+)?|[A-Za-z_%][A-Za-z0-9_]*")

    def parse(self, raw_unit: str) -> tuple[DimVector | None, float, bool, bool]:
        u = (raw_unit or "").strip()
        if not u:
            return None, 1.0, False, False
        low = u.lower()
        if low in {"dimensionless", "unitless", "1", "none", "-", "n/a"}:
            return DIM_ONE, 1.0, False, True
        if u in {"°C", "degC", "C_deg", "Celsius"}:
            return DimVector.from_ints(th=1), 1.0, True, True
        # Normalize Unicode symbols & superscripts
        norm = (
            u.replace("µ", "u")
            .replace("μ", "u")
            .replace("Å", "A_ang")
            .replace("·", "*")
            .replace("⋅", "*")
            .replace("×", "*")
            .replace("−", "-")
            .replace("⁻", "-")
            .replace("²", "^2")
            .replace("³", "^3")
            .replace("¹", "^1")
            .replace("⁰", "^0")
            .replace("Ω", "Ohm")
        )
        # Convert space between unit terms into multiplication: `J mol^-1 K^-1`
        tokens = self._TOK_RE.findall(norm)
        if not tokens:
            return None, 1.0, False, False
        # Insert implicit '*' between adjacent unit tokens / ')' and '('
        expanded: list[str] = []
        for tok in tokens:
            if expanded:
                prev = expanded[-1]
                prev_atom = prev not in {"*", "/", "^", "**", "("}
                curr_atom = tok not in {"*", "/", "^", "**", ")"}
                if prev_atom and curr_atom:
                    expanded.append("*")
            expanded.append(tok)

        self._toks = expanded
        self._pos = 0
        try:
            dim, scale = self._parse_prod()
            if self._pos != len(self._toks):
                return None, 1.0, False, False
            return dim, scale, False, True
        except Exception:  # noqa: BLE001
            return None, 1.0, False, False

    def _peek(self) -> str | None:
        return self._toks[self._pos] if self._pos < len(self._toks) else None

    def _eat(self) -> str:
        t = self._toks[self._pos]
        self._pos += 1
        return t

    def _parse_prod(self) -> tuple[DimVector, float]:
        dim, scale = self._parse_pow()
        while self._peek() in {"*", "/"}:
            op = self._eat()
            rdim, rscale = self._parse_pow()
            if op == "*":
                dim = dim * rdim
                scale = scale * rscale
            else:
                dim = dim / rdim
                scale = scale / rscale
        return dim, scale

    def _parse_pow(self) -> tuple[DimVector, float]:
        dim, scale = self._parse_atom()
        if self._peek() in {"^", "**"}:
            self._eat()
            exp_val = self._parse_exponent()
            dim = dim.power(exp_val)
            scale = scale ** float(exp_val)
        return dim, scale

    def _parse_exponent(self) -> Fraction:
        if self._peek() == "(":
            self._eat()
            num = Fraction(self._eat())
            if self._peek() == "/":
                self._eat()
                den = Fraction(self._eat())
                num = num / den
            if self._peek() == ")":
                self._eat()
            return num
        return Fraction(self._eat())

    def _parse_atom(self) -> tuple[DimVector, float]:
        tok = self._peek()
        if tok is None:
            raise ValueError("Unexpected end of unit expression")
        if tok == "(":
            self._eat()
            dim, scale = self._parse_prod()
            if self._peek() == ")":
                self._eat()
            return dim, scale
        self._eat()
        if tok in _UNIT_CATALOG:
            return _UNIT_CATALOG[tok]
        try:
            num = float(tok)
            return DIM_ONE, num
        except ValueError as exc:
            raise ValueError(f"Unknown unit token: {tok}") from exc


# --- Lightweight Pure-Python Algebraic AST ---

@dataclass
class NumLit:
    value: float


@dataclass
class VarRef:
    name: str


@dataclass
class UnaryNode:
    op: str
    operand: Any


@dataclass
class BinaryNode:
    op: str
    left: Any
    right: Any


@dataclass
class FuncCallNode:
    func: str
    arg: Any


class RecursiveExprParser:
    """Clean pure-Python recursive-descent expression parser (SymPy-independent)."""

    _TOK_RE = re.compile(r"\*\*|\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|[A-Za-z][A-Za-z0-9_]*|[+\-*/()]")

    def parse(self, expr: str) -> Any | None:
        toks = self._TOK_RE.findall(expr or "")
        if not toks:
            return None
        self._toks = toks
        self._pos = 0
        try:
            node = self._expr()
            if self._pos != len(self._toks):
                return None
            return node
        except Exception:  # noqa: BLE001
            return None

    def _peek(self) -> str | None:
        return self._toks[self._pos] if self._pos < len(self._toks) else None

    def _eat(self) -> str:
        t = self._toks[self._pos]
        self._pos += 1
        return t

    def _expr(self) -> Any:
        node = self._term()
        while self._peek() in {"+", "-"}:
            op = self._eat()
            node = BinaryNode(op, node, self._term())
        return node

    def _term(self) -> Any:
        node = self._unary()
        while self._peek() in {"*", "/"}:
            op = self._eat()
            node = BinaryNode(op, node, self._unary())
        return node

    def _unary(self) -> Any:
        if self._peek() in {"+", "-"}:
            op = self._eat()
            return UnaryNode(op, self._unary())
        return self._power()

    def _power(self) -> Any:
        base = self._primary()
        if self._peek() == "**":
            self._eat()
            exp = self._unary()
            return BinaryNode("**", base, exp)
        return base

    def _primary(self) -> Any:
        tok = self._peek()
        if tok is None:
            raise ValueError("Unexpected EOF")
        if tok == "(":
            self._eat()
            inner = self._expr()
            if self._peek() != ")":
                raise ValueError("Unclosed parenthesis")
            self._eat()
            return inner
        self._eat()
        if re.match(r"^\d", tok):
            return NumLit(float(tok))
        if re.match(r"^[A-Za-z]", tok):
            if self._peek() == "(":
                self._eat()
                arg = self._expr()
                if self._peek() != ")":
                    raise ValueError(f"Unclosed call to {tok}")
                self._eat()
                return FuncCallNode(tok, arg)
            return VarRef(tok)
        raise ValueError(f"Unexpected token {tok}")


def _extract_constant_fraction(node: Any) -> Fraction | None:
    if isinstance(node, NumLit):
        return Fraction(node.value).limit_denominator(1000)
    if isinstance(node, UnaryNode):
        inner = _extract_constant_fraction(node.operand)
        if inner is None:
            return None
        return -inner if node.op == "-" else inner
    if isinstance(node, BinaryNode):
        l = _extract_constant_fraction(node.left)
        r = _extract_constant_fraction(node.right)
        if l is None or r is None:
            return None
        if node.op == "+":
            return l + r
        if node.op == "-":
            return l - r
        if node.op == "*":
            return l * r
        if node.op == "/" and r != 0:
            return l / r
    return None


@dataclass
class DimensionIssue:
    code: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "detail": self.detail}


@dataclass
class EquationAudit:
    formula_id: str
    si_status: str
    lhs_si: str
    rhs_si: str
    lhs_vector: list[float] | None
    rhs_vector: list[float] | None
    issues: list[DimensionIssue] = field(default_factory=list)
    numeric_status: str = "not_evaluated"
    recomputed_si: float | None = None
    recomputed_si_formatted: str = ""
    recomputed_unit: str = ""
    paper_reported_si: float | None = None
    relative_discrepancy: float | None = None
    missing_inputs: list[str] = field(default_factory=list)
    chained_dependencies: list[str] = field(default_factory=list)
    sympy_simplified: str = ""
    asymptotic_limits: dict[str, dict[str, str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "formula_id": self.formula_id,
            "si_status": self.si_status,
            "lhs_si": self.lhs_si,
            "rhs_si": self.rhs_si,
            "lhs_vector": self.lhs_vector,
            "rhs_vector": self.rhs_vector,
            "issues": [i.to_dict() for i in self.issues],
            "numeric_status": self.numeric_status,
            "recomputed_si": self.recomputed_si,
            "recomputed_si_formatted": self.recomputed_si_formatted,
            "recomputed_unit": self.recomputed_unit,
            "paper_reported_si": self.paper_reported_si,
            "relative_discrepancy": self.relative_discrepancy,
            "missing_inputs": list(self.missing_inputs),
            "chained_dependencies": list(self.chained_dependencies),
            "sympy_simplified": self.sympy_simplified,
            "asymptotic_limits": dict(self.asymptotic_limits),
        }


class DimensionalAlgebraAuditor:
    """Runs 7-dim SI checks, strict chained numerical evaluation, and optional SymPy analysis."""

    def __init__(self) -> None:
        self.unit_parser = SIUnitParser()
        self.expr_parser = RecursiveExprParser()

    def audit_corpus(self, bundle: CorpusBundle) -> tuple[dict[str, dict[str, Any]], list[EquationAudit]]:
        # 1. Resolve unit -> (DimVector, scale_to_SI, si_value) for every symbol
        symbol_si_meta: dict[str, dict[str, Any]] = {}
        sym_dims: dict[str, DimVector] = {}
        sym_values_si: dict[str, float] = {}
        sym_sources: dict[str, str] = {}

        for key, entry in bundle.symbols.items():
            dim, scale, is_c, ok = self.unit_parser.parse(entry.unit)
            val_si: float | None = None
            if entry.value is not None and entry.provenance_tier != "unreported_in_source":
                if is_c:
                    val_si = entry.value + 273.15
                elif ok:
                    val_si = entry.value * scale
                else:
                    val_si = entry.value
                sym_values_si[key] = val_si
                sym_sources[key] = entry.provenance_tier
            if dim is not None:
                sym_dims[key] = dim
            symbol_si_meta[key] = {
                "si_label": dim.format_si() if dim is not None else "unknown",
                "si_vector": dim.as_float_list() if dim is not None else None,
                "scale_to_si": scale,
                "value_si": val_si,
                "unit_parsed_ok": ok,
            }

        # 2. First pass: dimensional checks + AST parsing + SymPy symbolic probe
        audits: list[EquationAudit] = []
        parsed_pairs: list[tuple[FormulaNode, Any | None, Any | None, EquationAudit]] = []

        for eq in bundle.formulas:
            lhs_ast = self.expr_parser.parse(eq.lhs_expr) if eq.lhs_expr else None
            rhs_ast = self.expr_parser.parse(eq.rhs_expr) if eq.rhs_expr else None
            audit = self._audit_single_dimension(eq, lhs_ast, rhs_ast, sym_dims)
            if rhs_ast is not None:
                simp, limits = self._run_sympy_probe(eq)
                audit.sympy_simplified = simp
                audit.asymptotic_limits = limits
            audits.append(audit)
            parsed_pairs.append((eq, lhs_ast, rhs_ast, audit))

        # 3. Multi-pass topological strict numerical recomputation (zero-fill strictly forbidden!)
        derived_values: dict[str, tuple[float, str]] = {}
        max_passes = max(1, len(parsed_pairs))
        for _ in range(max_passes):
            progressed = False
            for eq, lhs_ast, rhs_ast, audit in parsed_pairs:
                if audit.numeric_status in {"computed_exact_si", "computed_chained_si"}:
                    continue
                if rhs_ast is None:
                    audit.numeric_status = "unparseable_expression"
                    continue
                known_env = dict(sym_values_si)
                for dk, (dv, _) in derived_values.items():
                    known_env.setdefault(dk, dv)
                val, missing, used_chained, err = self._eval_numeric_strict(rhs_ast, known_env, derived_values)
                if err:
                    audit.numeric_status = err
                    audit.missing_inputs = missing
                    continue
                if missing:
                    audit.numeric_status = "blocked_missing_inputs"
                    audit.missing_inputs = missing
                    continue
                if val is not None and math.isfinite(val):
                    audit.recomputed_si = val
                    audit.recomputed_si_formatted = format_sci_exact(val)
                    audit.recomputed_unit = audit.rhs_si
                    audit.chained_dependencies = used_chained
                    audit.missing_inputs = []
                    audit.numeric_status = "computed_chained_si" if used_chained else "computed_exact_si"
                    # Compare against paper reported value if LHS is a single reported symbol
                    if isinstance(lhs_ast, VarRef):
                        target_sym = lhs_ast.name
                        if target_sym in sym_values_si:
                            rep = sym_values_si[target_sym]
                            audit.paper_reported_si = rep
                            denom = max(abs(rep), 1e-30)
                            audit.relative_discrepancy = abs(val - rep) / denom
                        elif target_sym not in derived_values:
                            derived_values[target_sym] = (val, eq.formula_id)
                            progressed = True
            if not progressed:
                break

        return symbol_si_meta, audits

    def _audit_single_dimension(
        self,
        eq: FormulaNode,
        lhs_ast: Any | None,
        rhs_ast: Any | None,
        sym_dims: dict[str, DimVector],
    ) -> EquationAudit:
        issues: list[DimensionIssue] = []
        unknown_syms: list[str] = []

        lhs_dim = self._infer_dim(lhs_ast, sym_dims, issues, unknown_syms) if lhs_ast is not None else None
        rhs_dim = self._infer_dim(rhs_ast, sym_dims, issues, unknown_syms) if rhs_ast is not None else None

        if lhs_dim is not None and rhs_dim is not None and lhs_dim != rhs_dim:
            diff = lhs_dim / rhs_dim
            issues.append(
                DimensionIssue(
                    code="lhs_rhs_dimension_mismatch",
                    detail=f"LHS [{lhs_dim.format_si()}] != RHS [{rhs_dim.format_si()}] (ratio={diff.format_si()})",
                )
            )

        if issues:
            si_status = "inhomogeneous_fail"
        elif lhs_dim is not None and rhs_dim is not None:
            si_status = "homogeneous_pass"
        elif rhs_dim is not None and lhs_ast is None:
            si_status = "expression_only_checked"
        else:
            si_status = "incomplete_units"

        return EquationAudit(
            formula_id=eq.formula_id,
            si_status=si_status,
            lhs_si=lhs_dim.format_si() if lhs_dim is not None else "unknown",
            rhs_si=rhs_dim.format_si() if rhs_dim is not None else "unknown",
            lhs_vector=lhs_dim.as_float_list() if lhs_dim is not None else None,
            rhs_vector=rhs_dim.as_float_list() if rhs_dim is not None else None,
            issues=issues,
        )

    def _infer_dim(
        self,
        node: Any,
        sym_dims: dict[str, DimVector],
        issues: list[DimensionIssue],
        unknown_syms: list[str],
    ) -> DimVector | None:
        if node is None:
            return None
        if isinstance(node, NumLit):
            return DIM_ONE
        if isinstance(node, VarRef):
            if node.name in {"pi", "e"}:
                return DIM_ONE
            if node.name in sym_dims:
                return sym_dims[node.name]
            if node.name not in unknown_syms:
                unknown_syms.append(node.name)
            return None
        if isinstance(node, UnaryNode):
            return self._infer_dim(node.operand, sym_dims, issues, unknown_syms)
        if isinstance(node, FuncCallNode):
            arg_dim = self._infer_dim(node.arg, sym_dims, issues, unknown_syms)
            if node.func == "sqrt":
                return arg_dim.power(Fraction(1, 2)) if arg_dim is not None else None
            if node.func == "abs":
                return arg_dim
            if node.func in TRANSCENDENTAL_FUNCS:
                if arg_dim is not None and not arg_dim.is_dimensionless():
                    issues.append(
                        DimensionIssue(
                            code="dimensioned_transcendental_arg",
                            detail=f"{node.func}(...) received dimensioned argument [{arg_dim.format_si()}]",
                        )
                    )
                return DIM_ONE
            return arg_dim
        if isinstance(node, BinaryNode):
            ld = self._infer_dim(node.left, sym_dims, issues, unknown_syms)
            rd = self._infer_dim(node.right, sym_dims, issues, unknown_syms)
            if node.op in {"+", "-"}:
                if ld is not None and rd is not None and ld != rd:
                    issues.append(
                        DimensionIssue(
                            code="additive_dimension_conflict",
                            detail=f"Cannot add/subtract [{ld.format_si()}] and [{rd.format_si()}]",
                        )
                    )
                return ld or rd
            if node.op == "*":
                return (ld * rd) if (ld is not None and rd is not None) else None
            if node.op == "/":
                return (ld / rd) if (ld is not None and rd is not None) else None
            if node.op == "**":
                if rd is not None and not rd.is_dimensionless():
                    issues.append(
                        DimensionIssue(
                            code="non_dimensionless_exponent",
                            detail=f"Exponent has non-zero dimension [{rd.format_si()}]",
                        )
                    )
                frac = _extract_constant_fraction(node.right)
                if ld is None:
                    return None
                if frac is not None:
                    return ld.power(frac)
                if ld.is_dimensionless():
                    return DIM_ONE
                issues.append(
                    DimensionIssue(
                        code="symbolic_exponent_on_dimensioned_base",
                        detail=f"Dimensioned base [{ld.format_si()}] raised to symbolic exponent",
                    )
                )
                return None
        return None

    def _eval_numeric_strict(
        self,
        node: Any,
        known_env: dict[str, float],
        derived_values: dict[str, tuple[float, str]],
    ) -> tuple[float | None, list[str], list[str], str]:
        missing: list[str] = []
        used_chained: list[str] = []

        def _walk(cur: Any) -> float | None:
            if isinstance(cur, NumLit):
                return cur.value
            if isinstance(cur, VarRef):
                if cur.name == "pi":
                    return math.pi
                if cur.name == "e":
                    return math.e
                if cur.name in known_env:
                    if cur.name in derived_values:
                        tag = f"{cur.name}<-{derived_values[cur.name][1]}"
                        if tag not in used_chained:
                            used_chained.append(tag)
                    return known_env[cur.name]
                if cur.name not in missing:
                    missing.append(cur.name)
                return None
            if isinstance(cur, UnaryNode):
                v = _walk(cur.operand)
                if v is None:
                    return None
                return -v if cur.op == "-" else v
            if isinstance(cur, BinaryNode):
                lv = _walk(cur.left)
                rv = _walk(cur.right)
                if lv is None or rv is None:
                    return None
                if cur.op == "+":
                    return lv + rv
                if cur.op == "-":
                    return lv - rv
                if cur.op == "*":
                    return lv * rv
                if cur.op == "/":
                    if rv == 0.0:
                        raise ZeroDivisionError("division by zero")
                    return lv / rv
                if cur.op == "**":
                    return lv ** rv
            if isinstance(cur, FuncCallNode):
                av = _walk(cur.arg)
                if av is None:
                    return None
                if cur.func == "exp":
                    return math.exp(av)
                if cur.func in {"ln", "log"}:
                    if av <= 0.0:
                        raise ValueError("log of non-positive value")
                    return math.log(av)
                if cur.func == "log10":
                    if av <= 0.0:
                        raise ValueError("log10 of non-positive value")
                    return math.log10(av)
                if cur.func == "sqrt":
                    if av < 0.0:
                        raise ValueError("sqrt of negative value")
                    return math.sqrt(av)
                if cur.func == "abs":
                    return abs(av)
                fn_map = {
                    "sin": math.sin, "cos": math.cos, "tan": math.tan,
                    "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh,
                    "asin": math.asin, "acos": math.acos, "atan": math.atan,
                    "erf": math.erf, "erfc": math.erfc,
                }
                if cur.func in fn_map:
                    return fn_map[cur.func](av)
                raise ValueError(f"Unsupported function {cur.func}")
            return None

        try:
            res = _walk(node)
        except (ZeroDivisionError, ValueError, OverflowError) as exc:
            return None, missing, used_chained, f"domain_singularity:{exc}"
        return res, missing, used_chained, ""

    def _run_sympy_probe(self, eq: FormulaNode) -> tuple[str, dict[str, dict[str, str]]]:
        if _sp is None or not eq.rhs_expr:
            return "", {}
        try:
            local_syms: dict[str, Any] = {
                "pi": _sp.pi, "e": _sp.E, "exp": _sp.exp, "ln": _sp.log, "log": _sp.log,
                "log10": lambda x: _sp.log(x, 10), "sqrt": _sp.sqrt, "abs": _sp.Abs,
                "sin": _sp.sin, "cos": _sp.cos, "tan": _sp.tan, "sinh": _sp.sinh,
                "cosh": _sp.cosh, "tanh": _sp.tanh, "erf": _sp.erf,
            }
            rhs_syms: list[str] = []
            for sname in eq.symbols_referenced:
                if sname == eq.lhs_expr:
                    continue
                if sname not in local_syms:
                    local_syms[sname] = _sp.Symbol(sname, positive=True)
                    rhs_syms.append(sname)
            expr = _sp.sympify(eq.rhs_expr, locals=local_syms)
            simplified = str(_sp.simplify(expr))
            limits: dict[str, dict[str, str]] = {}
            for sname in rhs_syms[:4]:
                sym_obj = local_syms[sname]
                lim_entry: dict[str, str] = {}
                try:
                    l0 = _sp.limit(expr, sym_obj, 0, "+")
                    lim_entry["to_0_plus"] = str(l0)[:64]
                except Exception:  # noqa: BLE001
                    pass
                try:
                    loo = _sp.limit(expr, sym_obj, _sp.oo)
                    lim_entry["to_oo"] = str(loo)[:64]
                except Exception:  # noqa: BLE001
                    pass
                if lim_entry:
                    limits[sname] = lim_entry
            return simplified[:200], limits
        except Exception:  # noqa: BLE001
            return "", {}
