"""The project ontology document: a narrowing-only governance file.

Specification section 10.3 (``spec/sdl-core-1.1.md``) lets a project declare an
``ontology.yaml`` that lists the relation kinds it *forbids*. The document can
only narrow the closed vocabulary of section 10.1; it can never extend it:

* a relation name in ``forbidden_relations`` that is not part of the closed
  vocabulary is ``SDL-E800`` — there is no mechanism by which a project can
  introduce a new relation kind;
* any other deviation from the narrowing-only shape — an extra key at either
  level, a ``forbidden_relations`` that is not a list, a root that is not a
  mapping — is an attempt to do more than narrow, and is ``SDL-E802``;
* a missing file means the project uses the Core vocabulary with no additional
  prohibitions, which is valid and is not an error (:func:`find_ontology`
  returns ``None`` and no diagnostic is produced).

The file is parsed with the same safe YAML subset as every other SDL document,
so a YAML-level violation carries the registry's ``SDL-E1xx`` codes and is
reported under the ``syntax`` phase, exactly like a violation in an SDL
document itself.

Per correction D of the ontology plan, the project ontology is validated against
the *typed relations of the Canonical IR*, never against raw YAML text: the
``SDL-E801`` check that judges a project's forbidden relations against the
relations actually in use lives in
:class:`~sdl.validation.ontology_checker.OntologyChecker`. This module owns the
document boundary only — it parses, shapes and reports; it never looks at a
graph.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sdl.diagnostics import ERROR, Report, json_pointer
from sdl.ontology.vocabulary import RELATION_NAMES, is_relation
from sdl.yaml.subset import SubsetError, location, node_at, parse_file

#: The name of the project ontology document, next to the project document.
ONTOLOGY_FILENAME = "ontology.yaml"


@dataclass(frozen=True)
class ProjectOntology:
    """A project's narrowing of the closed relation vocabulary.

    Attributes:
        forbidden: the relation names this project forbids. Always a subset of
            :data:`~sdl.ontology.vocabulary.RELATION_NAMES`; a name outside the
            closed vocabulary never reaches this set, because it is an
            ``SDL-E800`` error and the project fails before the IR is judged.
        path: the ``ontology.yaml`` the ontology was loaded from, when there
            was one. A missing file yields the empty ontology, which is valid.
    """

    forbidden: frozenset[str] = frozenset()
    path: Path | None = None

    def is_forbidden(self, name: str) -> bool:
        """Whether the project ontology forbids *name*."""

        return name in self.forbidden

    def allows(self, name: str) -> bool:
        """Whether the project ontology permits *name*."""

        return name not in self.forbidden


def find_ontology(document: Any) -> Path | None:
    """The path of the ``ontology.yaml`` next to *document*, when it exists.

    The ontology is a project-level governance file and is discovered beside
    the document it governs: the directory of the validated (or compiled)
    project document. A missing file yields ``None`` — that is the Core default
    and not an error (specification section 10.3).
    """

    candidate = Path(document).resolve().parent / ONTOLOGY_FILENAME
    return candidate if candidate.is_file() else None


def load_project_ontology(path: Any) -> tuple[ProjectOntology, Report]:
    """Parse and judge the project ontology document at *path*.

    Returns the parsed ontology together with a :class:`Report` carrying every
    diagnostic the document produced. The function is total: even a document
    with errors yields an ontology — the validly named relations it forbids —
    because a caller that gates on the report never sees the partial result,
    and a caller that does not still gets the narrowing it declared.

    A document is well-formed when it has exactly one shape: a top-level
    ``ontology:`` mapping whose only permitted key is ``forbidden_relations``,
    a list of names from the closed vocabulary. ``ontology:`` with no value,
    and ``forbidden_relations:`` with no value, declare nothing and are valid.
    """

    path = Path(path)
    report = Report()
    label = path.name

    try:
        parsed = parse_file(path)
    except SubsetError as error:
        report.add(
            "syntax", ERROR, error.code, error.message, label, error.line, error.column
        )
        return ProjectOntology(path=path), report
    except OSError as error:
        report.add("parse", ERROR, "SDL-E302", f"Cannot read {label}: {error}", label)
        return ProjectOntology(path=path), report

    data = parsed.data
    if data is None:
        # An explicit null document declares nothing: Core vocabulary, un-narrowed.
        return ProjectOntology(path=path), report

    if not isinstance(data, dict):
        _widening(
            report,
            parsed,
            label,
            [],
            "The ontology document must be a mapping with an 'ontology' section; "
            "the project ontology can only narrow the closed relation vocabulary.",
        )
        return ProjectOntology(path=path), report

    for key in data:
        if not isinstance(key, str) or key != "ontology":
            _widening(
                report,
                parsed,
                label,
                [key],
                "The project ontology can only narrow the closed relation "
                f"vocabulary; the top-level key {key!r} is not permitted.",
            )

    section = data.get("ontology")
    if section is None:
        # `ontology:` with no value declares nothing.
        return ProjectOntology(path=path), report
    if not isinstance(section, dict):
        _widening(
            report,
            parsed,
            label,
            ["ontology"],
            "The 'ontology' section must be a mapping; the project ontology can "
            "only narrow the closed relation vocabulary.",
        )
        return ProjectOntology(path=path), report

    for key in section:
        if not isinstance(key, str) or key != "forbidden_relations":
            _widening(
                report,
                parsed,
                label,
                ["ontology", key],
                "The project ontology can only narrow the closed relation "
                f"vocabulary; the key {key!r} under 'ontology' is not permitted. "
                "Only 'forbidden_relations' may narrow the vocabulary.",
            )

    listed = section.get("forbidden_relations")
    if listed is None:
        # `forbidden_relations:` with no value forbids nothing.
        return ProjectOntology(path=path), report
    if not isinstance(listed, list):
        _widening(
            report,
            parsed,
            label,
            ["ontology", "forbidden_relations"],
            "'forbidden_relations' must be a list of relation names from the "
            "closed vocabulary.",
        )
        return ProjectOntology(path=path), report

    forbidden: list[str] = []
    for index, item in enumerate(listed):
        if not isinstance(item, str):
            _widening(
                report,
                parsed,
                label,
                ["ontology", "forbidden_relations", index],
                "Entries of 'forbidden_relations' must be relation names from "
                f"the closed vocabulary; {item!r} is not a string.",
            )
        elif not is_relation(item):
            line, column = location(
                node_at(parsed.root, ["ontology", "forbidden_relations", index])
            )
            report.add(
                "ontology",
                ERROR,
                "SDL-E800",
                f"Relation kind {item!r} is not part of the closed vocabulary. "
                f"The vocabulary is closed: {', '.join(RELATION_NAMES)}.",
                label,
                line,
                column,
                json_pointer(["ontology", "forbidden_relations", index]),
            )
        else:
            forbidden.append(item)

    return ProjectOntology(forbidden=frozenset(forbidden), path=path), report


def _widening(
    report: Report,
    parsed: Any,
    label: str,
    parts: list[Any],
    message: str,
) -> None:
    """Record an ``SDL-E802`` widening/shape error with its position."""

    line, column = location(node_at(parsed.root, parts) if parts else None)
    report.add(
        "ontology",
        ERROR,
        "SDL-E802",
        message,
        label,
        line,
        column,
        json_pointer(parts) if parts else "",
    )


__all__ = [
    "ONTOLOGY_FILENAME",
    "ProjectOntology",
    "find_ontology",
    "load_project_ontology",
]