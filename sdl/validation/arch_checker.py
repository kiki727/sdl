"""The architectural layer of the Semantic Firewall.

Specification section 10.1 splits the controlled relation vocabulary into two
normative categories, and this checker owns the architectural one: the project
may narrow it, and the narrowing that exists today is

* ``constraints.forbidden_imports`` — it forbids specific ``DEPENDS_ON``
  pairs (module imports); a violation is ``SDL-E601``.

The signature-category relations (``RETURNS``, ``HAS_PARAMETER``) are checked
by the type system, never here, and the endpoint closedness of every controlled
relation is ``SDL-E803``, owned by the OntologyChecker. The project ontology
document (``ontology.yaml``) narrows the vocabulary further: its forbidden
relation kinds are judged on the compiled IR by the OntologyChecker as
``SDL-E801``, not here — the two narrowings are independent, and each violation
is reported by the checker that owns it.

The narrowing is keyed on the relations of the controlled vocabulary
(:mod:`sdl.ontology`), not on the surface of the graph: an edge is judged
because of the relation it carries, never because of the names its endpoints
happen to have.
"""

from sdl.ir.graph import SymbolGraph
from sdl.ir.symbols import ProjectSymbol
from sdl.ontology.ir_relations import controlled_edges

from .report import ValidationReport, ValidationError, Severity


class ArchitectureChecker:
    """Checks the architectural-category relations against project prohibitions."""

    def __init__(self, graph: SymbolGraph):
        self.graph = graph

    def validate(self) -> ValidationReport:
        report = ValidationReport()

        # 1. Find the project symbol to get constraints
        project = None
        for s in self.graph.symbols.values():
            if isinstance(s, ProjectSymbol):
                project = s
                break

        if not project:
            return report  # No project = no constraints

        constraints = project.metadata.get("constraints") or {}
        forbidden_imports = constraints.get("forbidden_imports", [])
        # format: [{"from": "ui", "deny": ["db", "infra"], "reason": "..."}]

        # 2. Check the controlled edges against the project's narrowing.
        #
        # The only narrowing mechanism today is forbidden_imports, which narrows
        # the DEPENDS_ON relation: a rule {from: A, deny: [B]} forbids the
        # architectural relation A --DEPENDS_ON--> B. The narrowing is keyed on
        # the relation, so an edge is judged because of the relation it carries,
        # never because of the names its endpoints happen to have.
        for edge, relation in controlled_edges(self.graph):
            if relation.name != "DEPENDS_ON":
                continue

            source_id = edge.source
            target_id = edge.target

            source_sym = self.graph.get_symbol(source_id)
            target_sym = self.graph.get_symbol(target_id)

            if not source_sym or not target_sym:
                continue

            # Check if this specific pair is forbidden
            for rule in forbidden_imports:
                if source_sym.name == rule.get("from") and \
                   target_sym.name in rule.get("deny", []):

                    report.add_error(ValidationError(
                        code="SDL-E601",
                        severity=Severity.ERROR,
                        source=source_id,
                        target=target_id,
                        message=f"Forbidden import: {source_sym.name} -> {target_sym.name}. Reason: {rule.get('reason')}"
                    ))

        return report