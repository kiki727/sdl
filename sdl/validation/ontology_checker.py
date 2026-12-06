"""The ontology checks of the Semantic Firewall.

Two governance boundaries of Core 1.1 (specification section 10) are judged
here, both against the *typed relations of the Canonical IR*, never against the
text of a document (correction D of the ontology plan):

* the closed relation vocabulary: every controlled edge whose source or target
  kind the vocabulary does not declare is an ``SDL-E803`` error;
* the project ontology: every controlled edge whose relation kind the project
  forbids in its ``ontology.yaml`` is an ``SDL-E801`` error.

The checks consume the IR's controlled edges through
:mod:`sdl.ontology.ir_relations`; the vocabulary itself remains the single
source of truth in :mod:`sdl.ontology.vocabulary`. They are silent on a
well-formed, un-narrowed project, because the lowering only builds controlled
edges between the kinds the vocabulary declares and a project without an
``ontology.yaml`` forbids nothing; they fire when a graph is malformed — a
lowering bug, a hand-built graph that misuses a relation — or when a project
forbids a relation its architecture actually uses.
"""

from __future__ import annotations

from typing import Optional

from sdl.ir.edges import Edge
from sdl.ir.graph import SymbolGraph
from sdl.ontology.ir_relations import controlled_edges, find_endpoint_violations
from sdl.ontology.project_ontology import ProjectOntology
from sdl.ontology.vocabulary import RelationKind

from .report import Severity, ValidationReport, ValidationError


class OntologyChecker:
    """Judges the controlled relations of the IR against the vocabulary.

    Attributes:
        graph: the Canonical IR whose controlled edges are judged.
        ontology: the project's narrowing of the vocabulary. The default is the
            empty ontology — the Core vocabulary with no additional
            prohibitions, which is what a missing ``ontology.yaml`` means.
    """

    def __init__(
        self,
        graph: SymbolGraph,
        ontology: Optional[ProjectOntology] = None,
    ):
        self.graph = graph
        self.ontology = ontology if ontology is not None else ProjectOntology()

    def validate(self) -> ValidationReport:
        report = ValidationReport()
        for violation in find_endpoint_violations(self.graph):
            report.add_error(
                ValidationError(
                    code="SDL-E803",
                    severity=Severity.ERROR,
                    source=violation.edge.source,
                    target=violation.edge.target,
                    message=violation.message,
                )
            )
        for edge, relation in self._forbidden_relations():
            report.add_error(
                ValidationError(
                    code="SDL-E801",
                    severity=Severity.ERROR,
                    source=edge.source,
                    target=edge.target,
                    message=(
                        f"The relation {relation.name} is forbidden by the "
                        f"project ontology, but this edge uses it."
                    ),
                )
            )
        return report

    def _forbidden_relations(self) -> list[tuple[Edge, RelationKind]]:
        """The controlled edges whose relation the project ontology forbids.

        Sorted by relation name and endpoints, so the same graph always yields
        the same findings in the same order.
        """

        if not self.ontology.forbidden:
            return []
        found = [
            (edge, relation)
            for edge, relation in controlled_edges(self.graph)
            if self.ontology.is_forbidden(relation.name)
        ]
        found.sort(
            key=lambda item: (item[1].name, str(item[0].source), str(item[0].target))
        )
        return found