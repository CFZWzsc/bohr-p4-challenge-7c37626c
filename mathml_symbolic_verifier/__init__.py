"""Clean-room MathML symbolic & 7-dimensional SI verification toolkit."""
from __future__ import annotations

__version__ = "1.0.0"

from .xml_mathml_parser import (
    CorpusBundle,
    CorpusIngestor,
    FormulaNode,
    MathMLTreeDecoder,
    MetricFact,
    SymbolEntry,
    TextPassage,
)
from .dimension_algebra_check import (
    DimVector,
    DimensionalAlgebraAuditor,
    DimensionIssue,
    EquationAudit,
    SIUnitParser,
)
from .honesty_contract_sync import (
    BRIEF_MAX_BYTES,
    RESULT_JSON_MAX_BYTES,
    HonestyContractAuditor,
    prepare_workspace,
)

__all__ = [
    "__version__",
    "BRIEF_MAX_BYTES",
    "RESULT_JSON_MAX_BYTES",
    "CorpusBundle",
    "CorpusIngestor",
    "DimVector",
    "DimensionalAlgebraAuditor",
    "DimensionIssue",
    "EquationAudit",
    "FormulaNode",
    "HonestyContractAuditor",
    "MathMLTreeDecoder",
    "MetricFact",
    "SIUnitParser",
    "SymbolEntry",
    "TextPassage",
    "prepare_workspace",
]
