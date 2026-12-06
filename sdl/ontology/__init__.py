"""The ontology layer of SDL Core 1.1.

Core 1.1 introduces a controlled vocabulary of architectural relation kinds,
enforced as a governance boundary. The layer is deliberately small: a closed
vocabulary (``sdl.ontology.vocabulary``) plus the checks that consume it. There
is no OWL, no RDF and no open-world reasoning — SDL is fail-closed everywhere,
and the ontology follows the same philosophy.

The vocabulary is the single source of truth for which relation kinds exist. A
project may only *narrow* it (forbid relations); it may never widen it, and a
relation outside the vocabulary is a hard error (``SDL-E8xx``). Changing the
vocabulary itself requires a specification amendment and a Major version bump.
"""

from sdl.ontology.project_ontology import (
    ProjectOntology,
    find_ontology,
    load_project_ontology,
)
from sdl.ontology.vocabulary import (
    RELATION_NAMES,
    VOCABULARY,
    RelationCategory,
    RelationKind,
    is_relation,
    relation,
    relation_names,
    relations_for_category,
)

__all__ = [
    "RELATION_NAMES",
    "VOCABULARY",
    "ProjectOntology",
    "RelationCategory",
    "RelationKind",
    "find_ontology",
    "is_relation",
    "load_project_ontology",
    "relation",
    "relation_names",
    "relations_for_category",
]