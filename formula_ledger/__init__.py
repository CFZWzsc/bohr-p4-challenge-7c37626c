"""Clean-room mathematical formula parsing, 7-dim SI algebra, and abstention audit kit."""

from .mml_parser import CorpusBundle, FormulaNode, ParagraphRecord, harvest_input_corpus
from .si_algebra import DimVec, EquationAudit, audit_formula_system, parse_unit_spec
from .abstention_probe import AbstentionAssessment, SymbolRecord, analyze_corpus_provenance
from .contract_auditor import build_work_dossier, finalize_output_contract

__all__ = [
    "CorpusBundle",
    "FormulaNode",
    "ParagraphRecord",
    "harvest_input_corpus",
    "DimVec",
    "EquationAudit",
    "audit_formula_system",
    "parse_unit_spec",
    "AbstentionAssessment",
    "SymbolRecord",
    "analyze_corpus_provenance",
    "build_work_dossier",
    "finalize_output_contract",
]

__version__ = "2.0.0"
