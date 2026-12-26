"""Exact 7-base SI dimensional algebra, recursive-descent expression evaluator, and chained solver.

Implements exact rational exponents [M, L, T, I, Theta, N, J] via `fractions.Fraction`.
Guards optional `sympy` symbolic checks with `try ... except ImportError:`.
Strictly refuses to substitute `0` for unreported variables.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

try:
    import sympy as _sp  # type: ignore
except ImportError:
    _sp = None

from .mml_parser import FormulaNode

SI_BASES: tuple[str, ...] = ("M", "L", "T", "I", "Theta", "N", "J")


@dataclass(frozen=True)
class DimVec:
    M: Fraction = Fraction(0)
    L: Fraction = Fraction(0)
    T: Fraction = Fraction(0)
    I: Fraction = Fraction(0)
    Theta: Fraction = Fraction(0)
    N: Fraction = Fraction(0)
    J: Fraction = Fraction(0)

    def as_tuple(self) -> tuple[Fraction, ...]:
        return (self.M, self.L, self.T, self.I, self.Theta, self.N, self.J)

    def as_float_list(self) -> list[float]:
        return [float(x) for x in self.as_tuple()]

    def is_dimensionless(self) -> bool:
        return all(x == 0 for x in self.as_tuple())

    def __add__(self, other: DimVec) -> DimVec:
        return DimVec(*(a + b for a, b in zip(self.as_tuple(), other.as_tuple())))

    def __sub__(self, other: DimVec) -> DimVec:
        return DimVec(*(a - b for a, b in zip(self.as_tuple(), other.as_tuple())))

    def scale(self, exp: Fraction) -> DimVec:
        return DimVec(*(a * exp for a in self.as_tuple()))

    def format_si(self) -> str:
        parts: list[str] = []
        for sym, val in zip(SI_BASES, self.as_tuple()):
            if val == 0:
                continue
            if val == 1:
                parts.append(sym)
            elif val.denominator == 1:
                parts.append(f"{sym}^{val.numerator}")
            else:
                parts.append(f"{sym}^({val.numerator}/{val.denominator})")
        return " ".join(parts) if parts else "1"


DIM_ZERO = DimVec()

# Canonical SI unit registry: unit_token -> (DimVec, multiplicative_scale_to_SI, additive_offset_to_SI)
UNIT_ATOMS: dict[str, tuple[DimVec, float, float]] = {
    "1": (DIM_ZERO, 1.0, 0.0),
    "dimensionless": (DIM_ZERO, 1.0, 0.0),
    "rad": (DIM_ZERO, 1.0, 0.0),
    "deg": (DIM_ZERO, math.pi / 180.0, 0.0),
    "%": (DIM_ZERO, 0.01, 0.0),
    "kg": (DimVec(M=Fraction(1)), 1.0, 0.0),
    "g": (DimVec(M=Fraction(1)), 1e-3, 0.0),
    "mg": (DimVec(M=Fraction(1)), 1e-6, 0.0),
    "ug": (DimVec(M=Fraction(1)), 1e-9, 0.0),
    "m": (DimVec(L=Fraction(1)), 1.0, 0.0),
    "km": (DimVec(L=Fraction(1)), 1e3, 0.0),
    "dm": (DimVec(L=Fraction(1)), 1e-1, 0.0),
    "cm": (DimVec(L=Fraction(1)), 1e-2, 0.0),
    "mm": (DimVec(L=Fraction(1)), 1e-3, 0.0),
    "um": (DimVec(L=Fraction(1)), 1e-6, 0.0),
    "nm": (DimVec(L=Fraction(1)), 1e-9, 0.0),
    "pm": (DimVec(L=Fraction(1)), 1e-12, 0.0),
    "Angstrom": (DimVec(L=Fraction(1)), 1e-10, 0.0),
    "s": (DimVec(T=Fraction(1)), 1.0, 0.0),
    "ms": (DimVec(T=Fraction(1)), 1e-3, 0.0),
    "us": (DimVec(T=Fraction(1)), 1e-6, 0.0),
    "ns": (DimVec(T=Fraction(1)), 1e-9, 0.0),
    "ps": (DimVec(T=Fraction(1)), 1e-12, 0.0),
    "min": (DimVec(T=Fraction(1)), 60.0, 0.0),
    "h": (DimVec(T=Fraction(1)), 3600.0, 0.0),
    "hr": (DimVec(T=Fraction(1)), 3600.0, 0.0),
    "day": (DimVec(T=Fraction(1)), 86400.0, 0.0),
    "A": (DimVec(I=Fraction(1)), 1.0, 0.0),
    "mA": (DimVec(I=Fraction(1)), 1e-3, 0.0),
    "uA": (DimVec(I=Fraction(1)), 1e-6, 0.0),
    "K": (DimVec(Theta=Fraction(1)), 1.0, 0.0),
    "degC": (DimVec(Theta=Fraction(1)), 1.0, 273.15),
    "C_temp": (DimVec(Theta=Fraction(1)), 1.0, 273.15),
    "mol": (DimVec(N=Fraction(1)), 1.0, 0.0),
    "mmol": (DimVec(N=Fraction(1)), 1e-3, 0.0),
    "umol": (DimVec(N=Fraction(1)), 1e-6, 0.0),
    "cd": (DimVec(J=Fraction(1)), 1.0, 0.0),
    # Derived SI units
    "Hz": (DimVec(T=Fraction(-1)), 1.0, 0.0),
    "kHz": (DimVec(T=Fraction(-1)), 1e3, 0.0),
    "MHz": (DimVec(T=Fraction(-1)), 1e6, 0.0),
    "GHz": (DimVec(T=Fraction(-1)), 1e9, 0.0),
    "N": (DimVec(M=Fraction(1), L=Fraction(1), T=Fraction(-2)), 1.0, 0.0),
    "kN": (DimVec(M=Fraction(1), L=Fraction(1), T=Fraction(-2)), 1e3, 0.0),
    "Pa": (DimVec(M=Fraction(1), L=Fraction(-1), T=Fraction(-2)), 1.0, 0.0),
    "kPa": (DimVec(M=Fraction(1), L=Fraction(-1), T=Fraction(-2)), 1e3, 0.0),
    "MPa": (DimVec(M=Fraction(1), L=Fraction(-1), T=Fraction(-2)), 1e6, 0.0),
    "GPa": (DimVec(M=Fraction(1), L=Fraction(-1), T=Fraction(-2)), 1e9, 0.0),
    "mPa": (DimVec(M=Fraction(1), L=Fraction(-1), T=Fraction(-2)), 1e-3, 0.0),
    "bar": (DimVec(M=Fraction(1), L=Fraction(-1), T=Fraction(-2)), 1e5, 0.0),
    "atm": (DimVec(M=Fraction(1), L=Fraction(-1), T=Fraction(-2)), 101325.0, 0.0),
    "J": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 1.0, 0.0),
    "kJ": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 1e3, 0.0),
    "MJ": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 1e6, 0.0),
    "mJ": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 1e-3, 0.0),
    "eV": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 1.602176634e-19, 0.0),
    "meV": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 1.602176634e-22, 0.0),
    "cal": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 4.184, 0.0),
    "kcal": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-2)), 4184.0, 0.0),
    "W": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-3)), 1.0, 0.0),
    "mW": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-3)), 1e-3, 0.0),
    "kW": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-3)), 1e3, 0.0),
    "C": (DimVec(T=Fraction(1), I=Fraction(1)), 1.0, 0.0),
    "V": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-3), I=Fraction(-1)), 1.0, 0.0),
    "mV": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-3), I=Fraction(-1)), 1e-3, 0.0),
    "Ohm": (DimVec(M=Fraction(1), L=Fraction(2), T=Fraction(-3), I=Fraction(-2)), 1.0, 0.0),
    "S": (DimVec(M=Fraction(-1), L=Fraction(-2), T=Fraction(3), I=Fraction(2)), 1.0, 0.0),
    "F": (DimVec(M=Fraction(-1), L=Fraction(-2), T=Fraction(4), I=Fraction(2)), 1.0, 0.0),
    "T": (DimVec(M=Fraction(1), T=Fraction(-2), I=Fraction(-1)), 1.0, 0.0),
    "L": (DimVec(L=Fraction(3)), 1e-3, 0.0),
    "mL": (DimVec(L=Fraction(3)), 1e-6, 0.0),
    "uL": (DimVec(L=Fraction(3)), 1e-9, 0.0),
    "M": (DimVec(L=Fraction(-3), N=Fraction(1)), 1e3, 0.0),
    "mM": (DimVec(L=Fraction(-3), N=Fraction(1)), 1.0, 0.0),
    "uM": (DimVec(L=Fraction(-3), N=Fraction(1)), 1e-3, 0.0),
}


@dataclass(frozen=True)
class UnitSpec:
    raw: str
    dim: DimVec | None
    scale_to_si: float
    offset_to_si: float
    parsed_ok: bool


def _normalize_unit_str(unit_raw: str) -> str:
    s = (unit_raw or "").strip()
    s = s.replace("\u00b5", "u").replace("\u03bc", "u").replace("\u212b", "Angstrom").replace("\u00c5", "Angstrom")
    s = s.replace("\u00b0C", "degC").replace("°C", "degC").replace("\u2212", "-")
    s = s.replace("\u00b7", "*").replace("\u22c5", "*").replace("·", "*")
    s = s.replace("²", "^2").replace("³", "^3").replace("⁻¹", "^-1").replace("⁻²", "^-2").replace("⁻³", "^-3")
    s = re.sub(r"\s+per\s+", "/", s, flags=re.I)
    s = re.sub(r"\s+", "*", s)
    return s


def parse_unit_spec(unit_raw: str | None) -> UnitSpec:
    """Parse compound unit expressions such as 'J/(mol*K)', 'm^2/s', 'Pa*s', 'kJ/mol', 'um'."""
    if not unit_raw or not str(unit_raw).strip():
        return UnitSpec(raw="", dim=None, scale_to_si=1.0, offset_to_si=0.0, parsed_ok=False)
    norm = _normalize_unit_str(str(unit_raw))
    if norm.lower() in {"none", "null", "n/a", "unknown", "not_reported"}:
        return UnitSpec(raw=str(unit_raw), dim=None, scale_to_si=1.0, offset_to_si=0.0, parsed_ok=False)
    if norm in UNIT_ATOMS:
        d, sc, off = UNIT_ATOMS[norm]
        return UnitSpec(raw=str(unit_raw), dim=d, scale_to_si=sc, offset_to_si=off, parsed_ok=True)

    toks = re.findall(r"[A-Za-z_%]+|[0-9]+(?:/[0-9]+)?|[\*/\(\)\^\-]", norm)
    pos = 0

    def _peek() -> str | None:
        return toks[pos] if pos < len(toks) else None

    def _consume(expected: str | None = None) -> str:
        nonlocal pos
        tok = toks[pos]
        if expected is not None and tok != expected:
            raise ValueError(f"Expected {expected}, got {tok}")
        pos += 1
        return tok

    def _parse_expr() -> tuple[DimVec, float]:
        dim, sc = _parse_factor()
        while _peek() in {"*", "/"}:
            op = _consume()
            rd, rs = _parse_factor()
            if op == "*":
                dim = dim + rd
                sc *= rs
            else:
                dim = dim - rd
                sc /= rs
        return dim, sc

    def _parse_factor() -> tuple[DimVec, float]:
        if _peek() == "(":
            _consume("(")
            dim, sc = _parse_expr()
            if _peek() == ")":
                _consume(")")
        else:
            atom = _consume()
            if atom not in UNIT_ATOMS:
                raise KeyError(f"Unknown unit atom: {atom}")
            dim, sc, _ = UNIT_ATOMS[atom]
        if _peek() == "^":
            _consume("^")
            sign = 1
            if _peek() == "-":
                _consume("-")
                sign = -1
            if _peek() == "(":
                _consume("(")
                if _peek() == "-":
                    _consume("-")
                    sign *= -1
                num_tok = _consume()
                if _peek() == ")":
                    _consume(")")
            else:
                num_tok = _consume()
            exp = Fraction(num_tok) * sign
            dim = dim.scale(exp)
            sc = sc ** float(exp)
        return dim, sc

    try:
        dim, sc = _parse_expr()
        if pos != len(toks):
            return UnitSpec(raw=str(unit_raw), dim=None, scale_to_si=1.0, offset_to_si=0.0, parsed_ok=False)
        return UnitSpec(raw=str(unit_raw), dim=dim, scale_to_si=sc, offset_to_si=0.0, parsed_ok=True)
    except Exception:
        return UnitSpec(raw=str(unit_raw), dim=None, scale_to_si=1.0, offset_to_si=0.0, parsed_ok=False)


# --- Typed AST nodes for our clean-room recursive-descent mathematical expression parser ---

@dataclass(frozen=True)
class ExprNum:
    value: float


@dataclass(frozen=True)
class ExprSym:
    name: str


@dataclass(frozen=True)
class ExprUnary:
    op: str
    operand: Any


@dataclass(frozen=True)
class ExprBinary:
    op: str
    left: Any
    right: Any


@dataclass(frozen=True)
class ExprCall:
    func: str
    arg: Any


_EXPR_TOKEN_RE = re.compile(
    r"\*\*|[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[+\-*/()^]"
)


class AlgebraicParser:
    def __init__(self, expr_text: str) -> None:
        self.tokens = _EXPR_TOKEN_RE.findall(expr_text.replace("^", "**"))
        self.idx = 0

    def _peek(self) -> str | None:
        return self.tokens[self.idx] if self.idx < len(self.tokens) else None

    def _take(self) -> str:
        tok = self.tokens[self.idx]
        self.idx += 1
        return tok

    def parse(self) -> Any:
        if not self.tokens:
            raise ValueError("empty_expression")
        node = self._parse_add()
        if self.idx != len(self.tokens):
            raise ValueError(f"trailing_token:{self.tokens[self.idx]}")
        return node

    def _parse_add(self) -> Any:
        node = self._parse_mul()
        while self._peek() in {"+", "-"}:
            op = self._take()
            node = ExprBinary(op=op, left=node, right=self._parse_mul())
        return node

    def _parse_mul(self) -> Any:
        node = self._parse_unary()
        while self._peek() in {"*", "/"}:
            op = self._take()
            node = ExprBinary(op=op, left=node, right=self._parse_unary())
        return node

    def _parse_unary(self) -> Any:
        if self._peek() in {"+", "-"}:
            op = self._take()
            return ExprUnary(op=op, operand=self._parse_unary())
        return self._parse_power()

    def _parse_power(self) -> Any:
        base = self._parse_primary()
        if self._peek() == "**":
            self._take()
            exp = self._parse_unary()
            return ExprBinary(op="**", left=base, right=exp)
        return base

    def _parse_primary(self) -> Any:
        tok = self._peek()
        if tok is None:
            raise ValueError("unexpected_eof")
        if tok == "(":
            self._take()
            inner = self._parse_add()
            if self._peek() == ")":
                self._take()
            return inner
        if re.fullmatch(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", tok):
            self._take()
            return ExprNum(value=float(tok))
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", tok):
            name = self._take()
            if self._peek() == "(":
                self._take()
                arg = self._parse_add()
                if self._peek() == ")":
                    self._take()
                return ExprCall(func=name.lower(), arg=arg)
            return ExprSym(name=name)
        raise ValueError(f"unexpected_token:{tok}")


TRANSCENDENTAL_FUNCS: frozenset[str] = frozenset(
    {"exp", "ln", "log", "log10", "log2", "sin", "cos", "tan", "sinh", "cosh", "tanh", "erf", "erfc"}
)


def _eval_dim_ast(
    node: Any,
    sym_dims: dict[str, DimVec],
    issues: list[str],
    missing_dims: list[str],
) -> DimVec | None:
    match node:
        case ExprNum():
            return DIM_ZERO
        case ExprSym(name=nm):
            if nm in {"pi", "e"}:
                return DIM_ZERO
            if nm in sym_dims:
                return sym_dims[nm]
            if nm not in missing_dims:
                missing_dims.append(nm)
            return None
        case ExprUnary(operand=sub):
            return _eval_dim_ast(sub, sym_dims, issues, missing_dims)
        case ExprBinary(op=op, left=l, right=r):
            ld = _eval_dim_ast(l, sym_dims, issues, missing_dims)
            rd = _eval_dim_ast(r, sym_dims, issues, missing_dims)
            match op:
                case "+" | "-":
                    if ld is not None and rd is not None and ld != rd:
                        issues.append(f"additive_dimension_mismatch:{ld.format_si()} vs {rd.format_si()}")
                    return ld if ld is not None else rd
                case "*":
                    return (ld + rd) if (ld is not None and rd is not None) else None
                case "/":
                    return (ld - rd) if (ld is not None and rd is not None) else None
                case "**":
                    if rd is not None and not rd.is_dimensionless():
                        issues.append(f"non_dimensionless_exponent:{rd.format_si()}")
                    if ld is None:
                        return None
                    # Extract constant numeric exponent when available
                    exp_val = _try_eval_const(r)
                    if exp_val is not None:
                        return ld.scale(Fraction(exp_val).limit_denominator(12))
                    if ld.is_dimensionless():
                        return DIM_ZERO
                    issues.append("symbolic_exponent_on_dimensioned_base")
                    return None
        case ExprCall(func=fn, arg=a):
            ad = _eval_dim_ast(a, sym_dims, issues, missing_dims)
            if fn in TRANSCENDENTAL_FUNCS:
                if ad is not None and not ad.is_dimensionless():
                    issues.append(f"transcendental_arg_not_dimensionless:{fn}({ad.format_si()})")
                return DIM_ZERO
            if fn == "sqrt":
                return ad.scale(Fraction(1, 2)) if ad is not None else None
            if fn == "abs":
                return ad
            return ad
    return None


def _try_eval_const(node: Any) -> float | None:
    match node:
        case ExprNum(value=v):
            return v
        case ExprUnary(op="-", operand=sub):
            sv = _try_eval_const(sub)
            return -sv if sv is not None else None
        case ExprUnary(op="+", operand=sub):
            return _try_eval_const(sub)
        case ExprBinary(op="/", left=l, right=r):
            lv, rv = _try_eval_const(l), _try_eval_const(r)
            if lv is not None and rv is not None and rv != 0:
                return lv / rv
            return None
        case _:
            return None


def _eval_numeric_ast(
    node: Any,
    sym_vals_si: dict[str, float],
    missing_vals: list[str],
) -> float | None:
    match node:
        case ExprNum(value=v):
            return v
        case ExprSym(name=nm):
            if nm == "pi":
                return math.pi
            if nm == "e":
                return math.e
            if nm in sym_vals_si:
                return sym_vals_si[nm]
            if nm not in missing_vals:
                missing_vals.append(nm)
            return None
        case ExprUnary(op=op, operand=sub):
            sv = _eval_numeric_ast(sub, sym_vals_si, missing_vals)
            if sv is None:
                return None
            return -sv if op == "-" else sv
        case ExprBinary(op=op, left=l, right=r):
            lv = _eval_numeric_ast(l, sym_vals_si, missing_vals)
            rv = _eval_numeric_ast(r, sym_vals_si, missing_vals)
            if lv is None or rv is None:
                return None
            match op:
                case "+":
                    return lv + rv
                case "-":
                    return lv - rv
                case "*":
                    return lv * rv
                case "/":
                    if rv == 0.0:
                        raise ZeroDivisionError("division_by_zero")
                    return lv / rv
                case "**":
                    return lv ** rv
        case ExprCall(func=fn, arg=a):
            av = _eval_numeric_ast(a, sym_vals_si, missing_vals)
            if av is None:
                return None
            match fn:
                case "exp":
                    return math.exp(av)
                case "ln" | "log":
                    return math.log(av)
                case "log10":
                    return math.log10(av)
                case "log2":
                    return math.log2(av)
                case "sqrt":
                    return math.sqrt(av)
                case "abs":
                    return abs(av)
                case "sin":
                    return math.sin(av)
                case "cos":
                    return math.cos(av)
                case "tan":
                    return math.tan(av)
                case "sinh":
                    return math.sinh(av)
                case "cosh":
                    return math.cosh(av)
                case "tanh":
                    return math.tanh(av)
                case "erf":
                    return math.erf(av)
                case "erfc":
                    return math.erfc(av)
                case _:
                    return None
    return None


def _probe_sympy_limits(rhs_expr: str, symbols_in_eq: list[str]) -> list[dict[str, str]]:
    """Run guarded SymPy asymptotic checks (var -> 0+ and var -> oo) on up to 3 variables."""
    if _sp is None or not rhs_expr:
        return []
    out: list[dict[str, str]] = []
    try:
        local_ns: dict[str, Any] = {
            "pi": _sp.pi,
            "e": _sp.E,
            "exp": _sp.exp,
            "ln": _sp.log,
            "log": _sp.log,
            "sqrt": _sp.sqrt,
            "sin": _sp.sin,
            "cos": _sp.cos,
            "tan": _sp.tan,
            "sinh": _sp.sinh,
            "cosh": _sp.cosh,
            "tanh": _sp.tanh,
            "erf": _sp.erf,
            "erfc": _sp.erfc,
        }
        for s in symbols_in_eq:
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", s) and s not in local_ns:
                local_ns[s] = _sp.Symbol(s, positive=True)
        sym_expr = _sp.sympify(rhs_expr, locals=local_ns)
        free = sorted((sym_expr.free_symbols), key=lambda z: z.name)[:3]
        for sym in free:
            try:
                lim0 = str(_sp.limit(sym_expr, sym, 0, dir="+"))
                lim_inf = str(_sp.limit(sym_expr, sym, _sp.oo))
                out.append({"symbol": sym.name, "limit_to_0_plus": lim0, "limit_to_infinity": lim_inf})
            except Exception:
                continue
    except Exception:
        return []
    return out


@dataclass
class EquationAudit:
    formula_id: str
    locator: str
    lhs_symbol: str
    si_status: str
    lhs_si: str
    rhs_si: str
    si_issues: list[str] = field(default_factory=list)
    missing_dim_symbols: list[str] = field(default_factory=list)
    numeric_status: str = "not_evaluated"
    numeric_value_si: float | None = None
    numeric_value_formatted: str = ""
    missing_numeric_symbols: list[str] = field(default_factory=list)
    chained_inputs: list[str] = field(default_factory=list)
    reported_comparison: dict[str, Any] = field(default_factory=dict)
    asymptotic_limits: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "formula_id": self.formula_id,
            "locator": self.locator,
            "lhs_symbol": self.lhs_symbol,
            "si_status": self.si_status,
            "lhs_si": self.lhs_si,
            "rhs_si": self.rhs_si,
            "si_issues": self.si_issues,
            "missing_dim_symbols": self.missing_dim_symbols,
            "numeric_status": self.numeric_status,
            "numeric_value_si": self.numeric_value_si,
            "numeric_value_formatted": self.numeric_value_formatted,
            "missing_numeric_symbols": self.missing_numeric_symbols,
            "chained_inputs": self.chained_inputs,
            "reported_comparison": self.reported_comparison,
            "asymptotic_limits": self.asymptotic_limits,
        }


def audit_formula_system(
    formulas: list[FormulaNode],
    sym_dims: dict[str, DimVec],
    sym_vals_si: dict[str, float],
) -> list[EquationAudit]:
    """Audit 7-dim SI homogeneity and perform topological multi-equation numeric substitution."""
    working_dims = dict(sym_dims)
    working_vals = dict(sym_vals_si)
    derived_from: dict[str, str] = {}

    parsed_pairs: list[tuple[FormulaNode, str, str, Any, Any, str]] = []
    for fn in formulas:
        expr = fn.expr_canonical.strip()
        if "=" in expr and "==" not in expr and "<=" not in expr and ">=" not in expr:
            lhs_raw, rhs_raw = expr.split("=", 1)
            lhs_raw, rhs_raw = lhs_raw.strip(), rhs_raw.strip()
        else:
            lhs_raw, rhs_raw = "", expr
        lhs_sym = lhs_raw if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", lhs_raw) else ""
        try:
            lhs_ast = AlgebraicParser(lhs_raw).parse() if lhs_raw else None
            rhs_ast = AlgebraicParser(rhs_raw).parse() if rhs_raw else None
            err = ""
        except Exception as exc:
            lhs_ast, rhs_ast, err = None, None, str(exc)
        parsed_pairs.append((fn, lhs_sym, rhs_raw, lhs_ast, rhs_ast, err))

    audits: dict[str, EquationAudit] = {}

    # Up to 3 topological passes so downstream equations can use SI outputs derived by upstream equations
    for _pass in range(3):
        progress = False
        for fn, lhs_sym, rhs_raw, lhs_ast, rhs_ast, parse_err in parsed_pairs:
            if parse_err or rhs_ast is None:
                audits[fn.formula_id] = EquationAudit(
                    formula_id=fn.formula_id,
                    locator=fn.locator,
                    lhs_symbol=lhs_sym,
                    si_status="expression_unparsed",
                    lhs_si="unknown",
                    rhs_si="unknown",
                    si_issues=[parse_err or "empty_rhs"],
                    numeric_status="unparsed_expression",
                )
                continue

            si_issues: list[str] = []
            miss_dims: list[str] = []
            rhs_dim = _eval_dim_ast(rhs_ast, working_dims, si_issues, miss_dims)
            lhs_dim = _eval_dim_ast(lhs_ast, working_dims, si_issues, miss_dims) if lhs_ast is not None else None

            if lhs_sym and lhs_sym not in working_dims and rhs_dim is not None:
                working_dims[lhs_sym] = rhs_dim
                lhs_dim = rhs_dim
                progress = True

            if si_issues:
                si_status = "inhomogeneous_violation"
            elif lhs_dim is not None and rhs_dim is not None:
                if lhs_dim == rhs_dim:
                    si_status = "homogeneous_pass"
                else:
                    si_status = "inhomogeneous_violation"
                    si_issues.append(f"lhs_rhs_mismatch:{lhs_dim.format_si()} != {rhs_dim.format_si()}")
            elif rhs_dim is not None and lhs_ast is None:
                si_status = "rhs_dimension_determined"
            else:
                si_status = "incomplete_unit_metadata"

            miss_vals: list[str] = []
            num_val: float | None = None
            num_status = "not_evaluated"
            try:
                num_val = _eval_numeric_ast(rhs_ast, working_vals, miss_vals)
                if num_val is not None and math.isfinite(num_val):
                    num_status = "computed_exact_si"
                elif miss_vals:
                    num_status = "insufficient_evidence_missing_inputs"
                else:
                    num_status = "non_finite_result"
            except ZeroDivisionError:
                num_status = "domain_error_division_by_zero"
            except ValueError as exc:
                num_status = f"domain_error:{exc}"

            chained = [f"{s}<-{derived_from[s]}" for s in fn.symbols if s in derived_from and s != lhs_sym]

            reported_cmp: dict[str, Any] = {}
            if num_val is not None and lhs_sym and lhs_sym in sym_vals_si:
                rep_si = sym_vals_si[lhs_sym]
                rel_err = abs(num_val - rep_si) / abs(rep_si) if rep_si != 0 else abs(num_val - rep_si)
                reported_cmp = {
                    "reported_si": rep_si,
                    "recomputed_si": num_val,
                    "relative_difference": float(f"{rel_err:.6g}"),
                    "consistent_within_1pct": rel_err <= 0.01,
                }

            if num_val is not None and lhs_sym and lhs_sym not in working_vals:
                working_vals[lhs_sym] = num_val
                derived_from[lhs_sym] = fn.formula_id
                progress = True

            existing_limits = audits[fn.formula_id].asymptotic_limits if fn.formula_id in audits else _probe_sympy_limits(rhs_raw, fn.symbols)
            audits[fn.formula_id] = EquationAudit(
                formula_id=fn.formula_id,
                locator=fn.locator,
                lhs_symbol=lhs_sym,
                si_status=si_status,
                lhs_si=lhs_dim.format_si() if lhs_dim is not None else "unknown",
                rhs_si=rhs_dim.format_si() if rhs_dim is not None else "unknown",
                si_issues=si_issues,
                missing_dim_symbols=miss_dims,
                numeric_status=num_status,
                numeric_value_si=num_val,
                numeric_value_formatted=(f"{num_val:.12g}" if num_val is not None else ""),
                missing_numeric_symbols=miss_vals,
                chained_inputs=chained,
                reported_comparison=reported_cmp,
                asymptotic_limits=existing_limits,
            )
        if not progress:
            break

    return [audits[fn.formula_id] for fn in formulas if fn.formula_id in audits]
