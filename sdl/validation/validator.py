from pathlib import Path
from typing import Optional

from sdl.ir.graph import SymbolGraph
from sdl.ontology.project_ontology import ProjectOntology
from .report import ValidationReport
from .reference_checker import ReferenceChecker
from .type_checker import TypeMismatchValidator
from .arch_checker import ArchitectureChecker
from .invariant_checker import InvariantChecker
from .compatibility import CompatibilityChecker
from .ontology_checker import OntologyChecker


class SDLValidator:
    """
    The main orchestrator for SDL semantic validation.

    The order matters: the reference checker runs first, so that the other
    checkers work on a graph whose references resolve.

    ``ontology`` is the project's narrowing of the closed relation vocabulary
    (specification section 10.3). The default is the empty ontology — the Core
    vocabulary with no additional prohibitions — so a caller that has no
    ``ontology.yaml`` changes nothing by passing one.
    """
    def __init__(
        self,
        graph: SymbolGraph,
        root: Optional[Path] = None,
        ontology: Optional[ProjectOntology] = None,
    ):
        self.graph = graph
        self.root = root
        self.validators = [
            ReferenceChecker(graph),
            TypeMismatchValidator(graph),
            ArchitectureChecker(graph),
            InvariantChecker(graph),
            CompatibilityChecker(graph, root),
            OntologyChecker(graph, ontology),
        ]

    def validate_all(self) -> ValidationReport:
        final_report = ValidationReport()
        for validator in self.validators:
            report = validator.validate()
            final_report.errors.extend(report.errors)
        return final_report
