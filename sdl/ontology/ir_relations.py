"""The bridge between the Canonical IR and the closed relation vocabulary.

The Canonical IR carries every relation as an :class:`~sdl.ir.edges.Edge` whose
``kind`` is an :class:`~sdl.ir.edges.EdgeKind`. Five of those edge kinds are the
controlled relation vocabulary of Core 1.1 (``DEPENDS_ON``, ``IMPLEMENTS``,
``CALLS``, ``RETURNS``, ``HAS_PARAMETER``); the rest (``CONTAINS``, ``HAS_STEP``,
``NEXT``, ``BINDS_TO`` and the flow bindings) are structural and are deliberately
not part of the vocabulary.

This module is the only place where the two meet. It answers two questions about
a :class:`~sdl.ir.graph.SymbolGraph`, and it answers them from the IR's *typed
relations* — never from document text (correction D of the ontology plan):

* :func:`relation_for_edge_kind` — which edge kinds are controlled relations;
* :func:`find_endpoint_violations` — whether a controlled edge connects the
  source and target kinds the vocabulary declares for that relation.

An edge whose endpoints the vocabulary does not allow is an
:class:`EndpointViolation`, reported downstream as ``SDL-E803``. The vocabulary
of :mod:`sdl.ontology.vocabulary` remains the single source of truth: the
controlled edge kinds are recognised by name, so a vocabulary change is reflected
here without a second list to maintain.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Optional, Tuple

from sdl.ir.edges import Edge, EdgeKind
from sdl.ir.graph import SymbolGraph
from sdl.ontology.vocabulary import RelationKind, VOCABULARY


def relation_for_edge_kind(kind: EdgeKind) -> Optional[RelationKind]:
    """Return the vocabulary relation carried by *kind*, or ``None``.

    The controlled relation kinds share their name with their vocabulary entry,
    so the lookup is by name. Every structural edge kind (``CONTAINS``,
    ``HAS_STEP``, ...) is not a controlled relation and yields ``None``.
    """

    return VOCABULARY.get(kind.name)


def is_controlled_edge_kind(kind: EdgeKind) -> bool:
    """Whether *kind* is one of the controlled relation kinds."""

    return kind.name in VOCABULARY


@dataclass(frozen=True)
class EndpointViolation:
    """A controlled edge whose endpoints the closed vocabulary does not allow.

    Attributes:
        relation: the vocabulary entry the edge's kind resolves to.
        edge: the offending edge of the Canonical IR.
        source_kind: the :class:`~sdl.ir.symbols.SymbolKind` name at the source.
        target_kind: the :class:`~sdl.ir.symbols.SymbolKind` name at the target.
    """

    relation: RelationKind
    edge: Edge
    source_kind: str
    target_kind: str

    @property
    def message(self) -> str:
        """A diagnostic-grade description of the endpoint mismatch."""

        return (
            f"The relation {self.relation.name} may connect "
            f"{' or '.join(sorted(self.relation.source_kinds))} to "
            f"{' or '.join(sorted(self.relation.target_kinds))}, "
            f"but this edge connects {self.source_kind} to {self.target_kind}."
        )


def controlled_edges(graph: SymbolGraph) -> Iterator[Tuple[Edge, RelationKind]]:
    """Yield ``(edge, relation)`` for every controlled edge of *graph*.

    Structural edges are skipped. The order follows the graph's edge insertion
    order, which the lowering makes deterministic.
    """

    for edge in graph.edges.values():
        relation = relation_for_edge_kind(edge.kind)
        if relation is not None:
            yield edge, relation


def find_endpoint_violations(graph: SymbolGraph) -> list[EndpointViolation]:
    """Return one violation per controlled edge with disallowed endpoints.

    An edge is judged against the source and target kinds the vocabulary declares
    for its relation. Edges whose endpoints cannot be resolved are skipped: a
    dangling reference is a reference error, owned by the reference checker, and
    its endpoint kinds cannot be judged until it resolves.

    The result is sorted by relation name and endpoints so that the same graph
    always yields the same violations in the same order.
    """

    violations: list[EndpointViolation] = []
    for edge, relation in controlled_edges(graph):
        source = graph.get_symbol(edge.source)
        target = graph.get_symbol(edge.target)
        if source is None or target is None:
            continue
        source_kind = source.kind.name
        target_kind = target.kind.name
        if source_kind in relation.source_kinds and target_kind in relation.target_kinds:
            continue
        violations.append(
            EndpointViolation(
                relation=relation,
                edge=edge,
                source_kind=source_kind,
                target_kind=target_kind,
            )
        )

    violations.sort(key=lambda item: (item.relation.name, str(item.edge.source), str(item.edge.target)))
    return violations


__all__ = [
    "EndpointViolation",
    "controlled_edges",
    "find_endpoint_violations",
    "is_controlled_edge_kind",
    "relation_for_edge_kind",
]