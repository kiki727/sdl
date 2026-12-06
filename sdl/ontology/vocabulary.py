"""The closed relation vocabulary of SDL Core 1.1.

This module is the single source of truth for the *controlled vocabulary of
architectural relation kinds*. It is a governance boundary, not a reasoning
engine:

* The vocabulary is **closed**. The set of relation kinds below is fixed by the
  specification (``spec/sdl-core-1.1.md``). A name that is not in
  :data:`VOCABULARY` is not a relation and is rejected with an ``SDL-E8xx``
  diagnostic. Adding a name here is a specification change and therefore requires
  a **Major** version bump (see ``spec/VERSIONING.md``).
* A project may only **narrow** the vocabulary (forbid relations), never widen
  it. Widening is rejected; see the ontology checks of the proposal layer.
* There is deliberately no open-world assumption and no OWL/RDF here. SDL is
  fail-closed everywhere else, and the ontology follows the same philosophy.

Two categories of relation kind are distinguished, and the distinction is
normative (specification section 10):

``ARCHITECTURAL``
    Relations between components and flow structure (``DEPENDS_ON``,
    ``IMPLEMENTS``, ``CALLS``). They are checked by the architectural layer.

``SIGNATURE``
    Typed relations between a method and a type (``RETURNS``,
    ``HAS_PARAMETER``). They live in the typed Canonical IR and are checked by
    the type system, not by the architectural layer.

Each :class:`RelationKind` records its category, the symbol kinds that may act
as its source and target, and its meaning. Those four facts are exactly what the
specification amendment has to state per relation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final


class RelationCategory(Enum):
    """The two normative categories of relation kind."""

    #: Component-to-component and flow-structure relations.
    ARCHITECTURAL = "architectural"
    #: Typed method-to-type relations carried by the Canonical IR.
    SIGNATURE = "signature"


@dataclass(frozen=True)
class RelationKind:
    """One entry of the closed relation vocabulary.

    Attributes:
        name: the canonical, upper-snake name of the relation (e.g.
            ``"DEPENDS_ON"``). This is the string a document or proposal would
            have to write to use the relation.
        category: :class:`RelationCategory` — architectural or signature level.
        source_kinds: the :class:`~sdl.ir.symbols.SymbolKind` names that may act
            as the source endpoint of the relation.
        target_kinds: the :class:`~sdl.ir.symbols.SymbolKind` names that may act
            as the target endpoint.
        semantics: the normative meaning of the relation, stated once here and
            repeated verbatim in the specification amendment.
    """

    name: str
    category: RelationCategory
    source_kinds: frozenset[str]
    target_kinds: frozenset[str]
    semantics: str


def _kind(
    name: str,
    category: RelationCategory,
    source: tuple[str, ...],
    target: tuple[str, ...],
    semantics: str,
) -> RelationKind:
    return RelationKind(
        name=name,
        category=category,
        source_kinds=frozenset(source),
        target_kinds=frozenset(target),
        semantics=semantics,
    )


#: The closed relation vocabulary. FIXED BY THE SPECIFICATION.
#:
#: Do not add, remove or rename an entry here without a specification amendment
#: and a Major version bump. A project's ``ontology.yaml`` may forbid entries of
#: this set; it may never introduce a name that is not in this set.
VOCABULARY: Final[dict[str, RelationKind]] = {
    kind.name: kind
    for kind in (
        _kind(
            "DEPENDS_ON",
            RelationCategory.ARCHITECTURAL,
            ("MODULE",),
            ("MODULE",),
            "The source module requires the target module to be present and "
            "correct. A structural dependency; it does not imply a runtime call.",
        ),
        _kind(
            "IMPLEMENTS",
            RelationCategory.ARCHITECTURAL,
            ("IMPLEMENTATION",),
            ("INTERFACE",),
            "The source implementation realises the contract of the target "
            "interface.",
        ),
        _kind(
            "CALLS",
            RelationCategory.ARCHITECTURAL,
            ("METHOD", "FLOW_STEP"),
            ("METHOD",),
            "The source invokes the target at runtime.",
        ),
        _kind(
            "RETURNS",
            RelationCategory.SIGNATURE,
            ("METHOD",),
            ("TYPE",),
            "The target type is the declared return type of the source method.",
        ),
        _kind(
            "HAS_PARAMETER",
            RelationCategory.SIGNATURE,
            ("METHOD",),
            ("TYPE",),
            "The target type is the declared type of a parameter of the source "
            "method.",
        ),
    )
}

#: The relation names, in vocabulary order.
RELATION_NAMES: Final[tuple[str, ...]] = tuple(VOCABULARY)


def is_relation(name: str) -> bool:
    """Return ``True`` when *name* is a relation of the closed vocabulary."""

    return name in VOCABULARY


def relation(name: str) -> RelationKind:
    """Return the :class:`RelationKind` for *name*.

    Raises:
        KeyError: when *name* is not part of the closed vocabulary. Callers that
            validate user input should use :func:`is_relation` first and report an
            ``SDL-E8xx`` diagnostic otherwise.
    """

    return VOCABULARY[name]


def relation_names() -> tuple[str, ...]:
    """Return every relation name of the closed vocabulary, in order."""

    return RELATION_NAMES


def relations_for_category(category: RelationCategory) -> tuple[RelationKind, ...]:
    """Return the relations of one category, in vocabulary order."""

    return tuple(kind for kind in VOCABULARY.values() if kind.category is category)