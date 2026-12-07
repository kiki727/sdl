"""The ontology layer: the closed relation vocabulary and its IR boundary.

These tests cover the Core 1.1 ontology layer that no other suite reaches:

* the closed vocabulary itself — its five relation kinds, their categories and
  their endpoint kinds are a specification contract (section 10.1), so a change
  to them must be a deliberate, tested change;
* the bridge between the Canonical IR and the vocabulary — which edge kinds are
  controlled relations, and whether an edge's endpoints are the ones the
  vocabulary declares;
* the OntologyChecker — it rejects an edge whose endpoints the vocabulary does
  not allow (SDL-E803), rejects an edge whose relation the project ontology
  forbids (SDL-E801), and is silent on a well-formed, un-narrowed graph;
* the project ``ontology.yaml`` (section 10.3) — its loader accepts a
  narrowing document, rejects an invented relation (SDL-E800) and any shape
  that is not a narrowing (SDL-E802), and treats a missing file as the valid
  Core default;
* the architectural layer (ArchitectureChecker) — its SDL-E601 narrowing is
  keyed on the DEPENDS_ON *relation* of the closed vocabulary, not on the
  surface shape of the graph, so symbols that merely share a name with a
  prohibition rule are never judged by it.

The endpoint and prohibition checks consume the typed relations of the IR,
never document text (correction D of the ontology plan), which is why these
tests build graphs and compile real examples rather than reading YAML.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from sdl.compiler import compile_project
from sdl.document import load_schemas, validate_path
from sdl.ir.edges import Edge, EdgeId, EdgeKind
from sdl.ir.graph import SymbolGraph
from sdl.ir.symbols import (
    ProjectSymbol,
    Symbol,
    SymbolId,
    SymbolKind,
)
from sdl.ontology.ir_relations import (
    find_endpoint_violations,
    is_controlled_edge_kind,
    relation_for_edge_kind,
)
from sdl.ontology.project_ontology import (
    ProjectOntology,
    find_ontology,
    load_project_ontology,
)
from sdl.ontology.vocabulary import (
    RELATION_NAMES,
    VOCABULARY,
    RelationCategory,
)
from sdl.validation.arch_checker import ArchitectureChecker
from sdl.validation.ontology_checker import OntologyChecker

EXAMPLES = REPO_ROOT / "examples"
PAYMENT = EXAMPLES / "payment_system" / "project.sdl.yaml"
HERO = EXAMPLES / "hero_site" / "project.sdl.yaml"


# ---------------------------------------------------------------------------
# The closed vocabulary is a specification contract
# ---------------------------------------------------------------------------


def test_the_closed_vocabulary_holds_exactly_five_relations() -> None:
    """The vocabulary is the five relations of specification section 10.1.

    This is the contract the specification fixes. Changing it — adding, removing
    or renaming a relation — is a specification change and a Major version bump,
    so it must be made here as well as in the specification.
    """
    assert RELATION_NAMES == ("DEPENDS_ON", "IMPLEMENTS", "CALLS", "RETURNS", "HAS_PARAMETER")
    assert set(VOCABULARY) == set(RELATION_NAMES)


def test_every_relation_is_categorised_and_typed() -> None:
    """Each relation states its category and the kinds it may connect.

    The three architectural relations connect components and flow structure; the
    two signature relations connect a method to a type. The categories are
    normative (section 10.1) and must not collapse into one another.
    """
    architectural = {"DEPENDS_ON", "IMPLEMENTS", "CALLS"}
    signature = {"RETURNS", "HAS_PARAMETER"}
    for name, kind in VOCABULARY.items():
        assert kind.name == name
        assert kind.source_kinds, f"{name} declares no source kinds"
        assert kind.target_kinds, f"{name} declares no target kinds"
        assert kind.semantics, f"{name} states no semantics"
        if name in architectural:
            assert kind.category is RelationCategory.ARCHITECTURAL, name
        else:
            assert kind.category is RelationCategory.SIGNATURE, name
    assert {n for n, k in VOCABULARY.items() if k.category is RelationCategory.ARCHITECTURAL} == architectural
    assert {n for n, k in VOCABULARY.items() if k.category is RelationCategory.SIGNATURE} == signature


def test_the_vocabulary_endpoint_kinds_are_real_symbol_kinds() -> None:
    """Every endpoint kind the vocabulary names is a SymbolKind of the IR.

    The vocabulary states endpoint kinds by name; the IR's SymbolKind enum is
    what an edge endpoint actually carries. If the two drift apart, the endpoint
    check would silently never fire, so the names must agree.
    """
    real = {member.name for member in SymbolKind}
    for kind in VOCABULARY.values():
        for name in kind.source_kinds | kind.target_kinds:
            assert name in real, f"{kind.name} names an unknown symbol kind {name!r}"


# ---------------------------------------------------------------------------
# The bridge between the IR and the vocabulary
# ---------------------------------------------------------------------------


def test_the_bridge_recognises_the_controlled_edge_kinds() -> None:
    """The five controlled edge kinds resolve to their relations; the rest do not."""
    controlled = {
        EdgeKind.DEPENDS_ON: "DEPENDS_ON",
        EdgeKind.IMPLEMENTS: "IMPLEMENTS",
        EdgeKind.CALLS: "CALLS",
        EdgeKind.RETURNS: "RETURNS",
        EdgeKind.HAS_PARAMETER: "HAS_PARAMETER",
    }
    for edge_kind, name in controlled.items():
        assert is_controlled_edge_kind(edge_kind)
        relation = relation_for_edge_kind(edge_kind)
        assert relation is not None and relation.name == name

    structural = [
        EdgeKind.CONTAINS,
        EdgeKind.HAS_STEP,
        EdgeKind.NEXT,
        EdgeKind.INPUT_BINDING,
        EdgeKind.OUTPUT_BINDING,
        EdgeKind.BINDS_TO,
    ]
    for edge_kind in structural:
        assert not is_controlled_edge_kind(edge_kind)
        assert relation_for_edge_kind(edge_kind) is None


# ---------------------------------------------------------------------------
# The endpoint check, on a graph built by hand
# ---------------------------------------------------------------------------


def _symbol(symbol_id: str, kind: SymbolKind) -> Symbol:
    return Symbol(id=SymbolId(symbol_id), kind=kind, name=symbol_id, qualified_name=symbol_id)


def _edge(edge_id: str, kind: EdgeKind, source: str, target: str) -> Edge:
    return Edge(id=EdgeId(edge_id), kind=kind, source=SymbolId(source), target=SymbolId(target))


def _graph_with(*items) -> SymbolGraph:
    """Build a graph from a flat sequence of symbols and edges."""
    graph = SymbolGraph()
    for item in items:
        if isinstance(item, Symbol):
            graph.add_symbol(item)
        elif isinstance(item, Edge):
            graph.add_edge(item)
        else:  # pragma: no cover - a test bug, not a library case
            raise TypeError(f"not a symbol or an edge: {item!r}")
    return graph


def test_the_endpoint_check_accepts_declared_endpoints() -> None:
    """An edge whose endpoints the vocabulary declares is not a violation."""
    graph = _graph_with(
        _symbol("ui", SymbolKind.MODULE),
        _symbol("db", SymbolKind.MODULE),
        _symbol("impl", SymbolKind.IMPLEMENTATION),
        _symbol("iface", SymbolKind.INTERFACE),
        _symbol("step", SymbolKind.FLOW_STEP),
        _symbol("method", SymbolKind.METHOD),
        _symbol("Order", SymbolKind.TYPE),
        _edge("dep", EdgeKind.DEPENDS_ON, "ui", "db"),
        _edge("imp", EdgeKind.IMPLEMENTS, "impl", "iface"),
        _edge("call", EdgeKind.CALLS, "step", "method"),
        _edge("ret", EdgeKind.RETURNS, "method", "Order"),
        _edge("param", EdgeKind.HAS_PARAMETER, "method", "Order"),
    )
    assert find_endpoint_violations(graph) == []


def test_the_endpoint_check_rejects_undeclared_endpoints() -> None:
    """An edge whose endpoints the vocabulary does not declare is SDL-E803.

    A Method at the source of IMPLEMENTS is the anomaly the builder used to
    create; the vocabulary declares IMPLEMENTS as Implementation -> Interface, so
    the check rejects it.
    """
    graph = _graph_with(
        _symbol("impl", SymbolKind.IMPLEMENTATION),
        _symbol("iface", SymbolKind.INTERFACE),
        _symbol("method", SymbolKind.METHOD),
        _symbol("Order", SymbolKind.TYPE),
        # IMPLEMENTS with a Method source: the source kind is not allowed.
        _edge("bad-implements", EdgeKind.IMPLEMENTS, "method", "iface"),
        # CALLS with a Type target: the target kind is not allowed.
        _edge("bad-calls", EdgeKind.CALLS, "method", "Order"),
    )
    violations = find_endpoint_violations(graph)
    assert len(violations) == 2
    by_relation = {item.relation.name: item for item in violations}
    assert by_relation["IMPLEMENTS"].source_kind == "METHOD"
    assert by_relation["IMPLEMENTS"].target_kind == "INTERFACE"
    assert by_relation["CALLS"].source_kind == "METHOD"
    assert by_relation["CALLS"].target_kind == "TYPE"


def test_the_endpoint_check_ignores_structural_edges() -> None:
    """Structural edges (CONTAINS, NEXT, ...) are not judged against the vocabulary."""
    graph = _graph_with(
        _symbol("iface", SymbolKind.INTERFACE),
        _symbol("method", SymbolKind.METHOD),
        _symbol("a", SymbolKind.FLOW_STEP),
        _symbol("b", SymbolKind.FLOW_STEP),
        _edge("contains", EdgeKind.CONTAINS, "iface", "method"),
        _edge("next", EdgeKind.NEXT, "a", "b"),
    )
    assert find_endpoint_violations(graph) == []


def test_the_ontology_checker_reports_e803() -> None:
    """The validation-layer checker turns a violation into an SDL-E803 error."""
    graph = _graph_with(
        _symbol("impl", SymbolKind.IMPLEMENTATION),
        _symbol("iface", SymbolKind.INTERFACE),
        _symbol("method", SymbolKind.METHOD),
        _edge("bad-implements", EdgeKind.IMPLEMENTS, "method", "iface"),
    )
    report = OntologyChecker(graph).validate()
    codes = report.codes()
    assert codes == {"SDL-E803"}
    assert not report.is_valid()


def test_the_ontology_checker_is_silent_on_a_valid_graph() -> None:
    """A well-formed graph produces no ontology diagnostics."""
    graph = _graph_with(
        _symbol("ui", SymbolKind.MODULE),
        _symbol("db", SymbolKind.MODULE),
        _symbol("impl", SymbolKind.IMPLEMENTATION),
        _symbol("iface", SymbolKind.INTERFACE),
        _edge("dep", EdgeKind.DEPENDS_ON, "ui", "db"),
        _edge("imp", EdgeKind.IMPLEMENTS, "impl", "iface"),
    )
    report = OntologyChecker(graph).validate()
    assert report.is_valid()
    assert report.codes() == set()


# ---------------------------------------------------------------------------
# The pipeline, on the real examples
# ---------------------------------------------------------------------------


def _compile(entry: Path):
    result = compile_project(entry)
    assert result.ok, result.report.as_dict()
    return result


def test_the_examples_produce_only_declared_relations() -> None:
    """Every controlled edge of a real project connects declared kinds.

    This is the end to end proof of correction D: the ontology constraint is
    checked against the semantics of the compiled system, and the lowering builds
    only edges the vocabulary allows. In particular every IMPLEMENTS edge starts
    at an implementation, never at a method.
    """
    for entry in (PAYMENT, HERO):
        result = _compile(entry)
        assert find_endpoint_violations(result.graph) == [], entry.name
        for edge in result.graph.edges.values():
            if edge.kind is not EdgeKind.IMPLEMENTS:
                continue
            source = result.graph.get_symbol(edge.source)
            assert source is not None
            assert source.kind is SymbolKind.IMPLEMENTATION, (
                f"{entry.name}: an IMPLEMENTS edge starts at {source.kind.name}"
            )


def test_the_pipeline_is_silent_on_the_examples() -> None:
    """The Semantic Firewall adds no SDL-E803 to a well-formed project."""
    for entry in (PAYMENT, HERO):
        result = _compile(entry)
        assert "SDL-E803" not in result.report.codes(), entry.name


def test_the_architecture_checker_narrows_only_the_depends_on_relation() -> None:
    """The SDL-E601 narrowing keys on the DEPENDS_ON relation, not on names.

    A project rule ``{from: ui, deny: [db]}`` forbids the architectural
    relation ``ui --DEPENDS_ON--> db``. Symbols that merely carry the same
    names at the ends of an IMPLEMENTS or CALLS edge are not imports, and
    the rule must not judge them: the narrowing is keyed on the controlled
    relation of the closed vocabulary, not on the surface of the graph.
    """
    project = ProjectSymbol(
        id=SymbolId("project"),
        kind=SymbolKind.PROJECT,
        name="project",
        qualified_name="project",
        metadata={
            "constraints": {
                "forbidden_imports": [{"from": "ui", "deny": ["db"], "reason": "layering"}]
            }
        },
    )
    graph = _graph_with(
        project,
        _symbol("ui", SymbolKind.MODULE),
        _symbol("db", SymbolKind.MODULE),
        # Symbols that carry the forbidden names but sit at the ends of
        # other controlled relations: not imports, never judged by E601.
        Symbol(id=SymbolId("impl-ui"), kind=SymbolKind.IMPLEMENTATION, name="ui", qualified_name="ui"),
        Symbol(id=SymbolId("iface-db"), kind=SymbolKind.INTERFACE, name="db", qualified_name="db"),
        Symbol(id=SymbolId("m-ui"), kind=SymbolKind.METHOD, name="ui", qualified_name="ui"),
        Symbol(id=SymbolId("m-db"), kind=SymbolKind.METHOD, name="db", qualified_name="db"),
        _edge("dep", EdgeKind.DEPENDS_ON, "ui", "db"),
        _edge("imp", EdgeKind.IMPLEMENTS, "impl-ui", "iface-db"),
        _edge("call", EdgeKind.CALLS, "m-ui", "m-db"),
    )
    report = ArchitectureChecker(graph).validate()
    assert report.codes() == {"SDL-E601"}
    errors = report.errors_only
    assert len(errors) == 1, [error.message for error in errors]
    assert "ui -> db" in errors[0].message


# ---------------------------------------------------------------------------
# The project ontology document (specification section 10.3)
# ---------------------------------------------------------------------------


def _write(folder: Path, name: str, text: str) -> Path:
    """Write *text* to *folder*/*name* and return the path."""

    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_the_project_ontology_loader_accepts_a_narrowing_document() -> None:
    """A well-formed ontology.yaml narrows the vocabulary and reports nothing."""
    with tempfile.TemporaryDirectory(prefix="sdl-ontology-") as folder:
        path = _write(
            Path(folder),
            "ontology.yaml",
            "ontology:\n"
            "  forbidden_relations:\n"
            "    - CALLS\n"
            "    - IMPLEMENTS\n",
        )
        ontology, report = load_project_ontology(path)
        assert report.codes() == set(), report.as_dict()
        assert ontology.forbidden == frozenset({"CALLS", "IMPLEMENTS"})
        assert ontology.is_forbidden("CALLS")
        assert ontology.allows("DEPENDS_ON")

        # An empty list narrows nothing and is valid.
        _write(Path(folder), "ontology.yaml", "ontology:\n  forbidden_relations: []\n")
        ontology, report = load_project_ontology(Path(folder) / "ontology.yaml")
        assert report.codes() == set()
        assert ontology.forbidden == frozenset()

        # An `ontology:` key with no value declares nothing, too.
        _write(Path(folder), "ontology.yaml", "ontology:\n")
        ontology, report = load_project_ontology(Path(folder) / "ontology.yaml")
        assert report.codes() == set()
        assert ontology.forbidden == frozenset()


def test_the_project_ontology_loader_rejects_an_invented_relation() -> None:
    """A relation name outside the closed vocabulary is SDL-E800 (section 10.2).

    There is no mechanism by which a project can introduce a new relation kind:
    ``MAGIC_CONNECTS`` — or ``calls``, in the wrong case — is a hard error,
    while the valid entries of the same list still narrow.
    """
    with tempfile.TemporaryDirectory(prefix="sdl-ontology-") as folder:
        path = _write(
            Path(folder),
            "ontology.yaml",
            "ontology:\n"
            "  forbidden_relations:\n"
            "    - MAGIC_CONNECTS\n"
            "    - CALLS\n"
            "    - calls\n",
        )
        ontology, report = load_project_ontology(path)
        assert report.codes() == {"SDL-E800"}
        messages = [error.message for error in report.errors]
        assert any("MAGIC_CONNECTS" in message for message in messages)
        # The closed vocabulary is case-sensitive: `calls` is not `CALLS`.
        assert any("'calls'" in message for message in messages)
        # The valid entry still narrows; the document fails on its errors.
        assert ontology.forbidden == frozenset({"CALLS"})


def test_the_project_ontology_loader_rejects_widening_attempts() -> None:
    """Any shape that is not a narrowing is SDL-E802 (section 10.2, rule 3)."""
    with tempfile.TemporaryDirectory(prefix="sdl-ontology-") as folder:
        folder = Path(folder)

        # An extra key under `ontology` tries to add to the vocabulary.
        _write(folder, "ontology.yaml", "ontology:\n  relations:\n    - MAGIC_CONNECTS\n")
        ontology, report = load_project_ontology(folder / "ontology.yaml")
        assert report.codes() == {"SDL-E802"}
        assert ontology.forbidden == frozenset()

        # An extra top-level key does the same from the root.
        _write(folder, "ontology.yaml", "relations:\n  - CALLS\n")
        _, report = load_project_ontology(folder / "ontology.yaml")
        assert report.codes() == {"SDL-E802"}

        # Both at once: both keys are reported, one code each.
        _write(folder, "ontology.yaml", "relations: []\nontology:\n  extra: []\n")
        _, report = load_project_ontology(folder / "ontology.yaml")
        assert report.codes() == {"SDL-E802"}
        assert len(report.errors) == 2


def test_the_project_ontology_loader_rejects_a_malformed_shape() -> None:
    """Shape violations of the narrowing-only contract are SDL-E802 or E1xx."""
    with tempfile.TemporaryDirectory(prefix="sdl-ontology-") as folder:
        folder = Path(folder)

        # forbidden_relations must be a list, not a scalar.
        _write(folder, "ontology.yaml", "ontology:\n  forbidden_relations: CALLS\n")
        _, report = load_project_ontology(folder / "ontology.yaml")
        assert report.codes() == {"SDL-E802"}

        # Entries must be strings.
        _write(folder, "ontology.yaml", "ontology:\n  forbidden_relations:\n    - 42\n")
        _, report = load_project_ontology(folder / "ontology.yaml")
        assert report.codes() == {"SDL-E802"}

        # The root must be a mapping.
        _write(folder, "ontology.yaml", "- CALLS\n")
        _, report = load_project_ontology(folder / "ontology.yaml")
        assert report.codes() == {"SDL-E802"}

        _write(folder, "ontology.yaml", "CALLS\n")
        _, report = load_project_ontology(folder / "ontology.yaml")
        assert report.codes() == {"SDL-E802"}

        # The YAML subset applies to ontology.yaml like every other document:
        # an empty file is not one YAML document.
        _write(folder, "ontology.yaml", "")
        _, report = load_project_ontology(folder / "ontology.yaml")
        assert "SDL-E102" in report.codes()


def test_a_missing_ontology_file_is_valid() -> None:
    """Section 10.3: a missing ontology.yaml means Core rules by default.

    It is valid and is not an error: discovery finds nothing, and the empty
    project ontology forbids no relation.
    """
    with tempfile.TemporaryDirectory(prefix="sdl-ontology-") as folder:
        assert find_ontology(Path(folder) / "project.sdl.yaml") is None
        ontology = ProjectOntology()
        for name in RELATION_NAMES:
            assert ontology.allows(name)
            assert not ontology.is_forbidden(name)


def test_the_ontology_checker_reports_forbidden_relations() -> None:
    """A forbidden relation in use is SDL-E801, judged on the IR (correction D).

    The prohibition is keyed on the relation of the closed vocabulary that the
    IR's controlled edges carry — never on symbol names, and never on YAML
    text: the checker consumes the graph.
    """
    graph = _graph_with(
        _symbol("ui", SymbolKind.MODULE),
        _symbol("db", SymbolKind.MODULE),
        _symbol("impl", SymbolKind.IMPLEMENTATION),
        _symbol("iface", SymbolKind.INTERFACE),
        _symbol("m-ui", SymbolKind.METHOD),
        _symbol("m-db", SymbolKind.METHOD),
        _edge("dep", EdgeKind.DEPENDS_ON, "ui", "db"),
        _edge("imp", EdgeKind.IMPLEMENTS, "impl", "iface"),
        _edge("call", EdgeKind.CALLS, "m-ui", "m-db"),
    )

    # No narrowing: silent, exactly as before the project ontology existed.
    assert OntologyChecker(graph).validate().is_valid()
    assert OntologyChecker(graph, ProjectOntology()).validate().is_valid()

    # Forbid CALLS: only the CALLS edge is judged.
    report = OntologyChecker(graph, ProjectOntology(frozenset({"CALLS"}))).validate()
    assert report.codes() == {"SDL-E801"}
    errors = report.errors_only
    assert len(errors) == 1
    assert "CALLS" in errors[0].message

    # Forbid every relation of the vocabulary: one finding per controlled edge.
    report = OntologyChecker(graph, ProjectOntology(frozenset(RELATION_NAMES))).validate()
    assert report.codes() == {"SDL-E801"}
    assert len(report.errors_only) == 3


def _copy_hello(target: Path) -> None:
    """Copy the hello example, source files included, into *target*."""

    source_root = EXAMPLES / "hello"
    for source in sorted(source_root.rglob("*")):
        if not source.is_file() or "__pycache__" in source.parts:
            continue
        destination = target / source.relative_to(source_root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())


def test_the_pipeline_enforces_the_project_ontology() -> None:
    """compile_project judges the compiled IR against the project's ontology.

    The hello project uses CALLS and IMPLEMENTS exactly once each, which makes
    it a precise fixture: forbidding one produces exactly one SDL-E801, and a
    malformed ontology.yaml gates the whole compilation before any IR exists.
    """
    with tempfile.TemporaryDirectory(prefix="sdl-pipeline-") as folder:
        target = Path(folder)
        _copy_hello(target)

        # No ontology.yaml: the Core vocabulary, no prohibitions — valid.
        result = compile_project(target / "project.sdl.yaml")
        assert result.ok, result.report.as_dict()
        assert not {"SDL-E800", "SDL-E801", "SDL-E802"} & result.report.codes()

        # Forbid CALLS: the hello project uses it once.
        _write(
            target,
            "ontology.yaml",
            "ontology:\n  forbidden_relations:\n    - CALLS\n",
        )
        result = compile_project(target / "project.sdl.yaml")
        assert not result.ok
        assert "SDL-E801" in result.report.codes()
        assert any("CALLS" in diagnostic.message for diagnostic in result.report.errors)

        # Forbid CALLS and IMPLEMENTS: hello uses each exactly once.
        _write(
            target,
            "ontology.yaml",
            "ontology:\n  forbidden_relations:\n    - CALLS\n    - IMPLEMENTS\n",
        )
        result = compile_project(target / "project.sdl.yaml")
        assert not result.ok
        e801 = [d for d in result.report.errors if d.code == "SDL-E801"]
        assert len(e801) == 2

        # A malformed ontology gates the whole project: E800 before any IR.
        _write(
            target,
            "ontology.yaml",
            "ontology:\n  forbidden_relations:\n    - MAGIC_CONNECTS\n",
        )
        result = compile_project(target / "project.sdl.yaml")
        assert not result.ok
        assert "SDL-E800" in result.report.codes()
        assert result.graph is None


def test_validate_path_reports_ontology_document_errors() -> None:
    """The document-level path — the one the conformance runner uses — judges
    ontology.yaml: E800 and E802 are visible here, E801 is not.

    E801 is an IR-level finding (the prohibition is judged against the typed
    relations of the compiled graph), so the document boundary stays silent on
    a valid narrowing document and speaks only of the document's own shape.
    """
    with tempfile.TemporaryDirectory(prefix="sdl-doc-") as folder:
        target = Path(folder)
        _copy_hello(target)
        schemas = load_schemas()

        # A valid narrowing document adds nothing at the document level.
        _write(target, "ontology.yaml", "ontology:\n  forbidden_relations:\n    - CALLS\n")
        report = validate_path(target / "project.sdl.yaml", schemas)
        assert report.status == "passed", report.as_dict()

        # An invented relation is E800 even through this path.
        _write(target, "ontology.yaml", "ontology:\n  forbidden_relations:\n    - MAGIC_CONNECTS\n")
        report = validate_path(target / "project.sdl.yaml", schemas)
        assert report.status == "failed"
        assert "SDL-E800" in report.codes()

        # A widening attempt is E802.
        _write(target, "ontology.yaml", "ontology:\n  relations: []\n")
        report = validate_path(target / "project.sdl.yaml", schemas)
        assert report.status == "failed"
        assert "SDL-E802" in report.codes()


# ---------------------------------------------------------------------------
# The proposal protocol as a governance boundary (specification section 10)
# ---------------------------------------------------------------------------


def _run_hello_proposal(patches: list, ontology: str | None):
    """Run a proposal against a copy of the hello example.

    *ontology* is the text of the project's ``ontology.yaml``, when the project
    has one. The proposal is approved, so an accepted proposal is merged.
    """
    from sdl.proposal.engine import ProposalEngine
    from sdl.proposal.models import Proposal

    with tempfile.TemporaryDirectory(prefix="sdl-ontology-prop-") as folder:
        target = Path(folder)
        _copy_hello(target)
        if ontology is not None:
            _write(target, "ontology.yaml", ontology)
        engine = ProposalEngine(target / "project.sdl.yaml")
        proposal = Proposal(
            id="prop_governance",
            target_version="1.0.0",
            author="test",
            rationale="The ontology governance check.",
            patches=list(patches),
            approve=True,
        )
        return engine.process_proposal(proposal, approved_by="test-suite")


def test_the_proposal_protocol_enforces_the_project_ontology() -> None:
    """The semantic simulation judges the proposal against the ontology.

    A proposal is a transaction over the documents of the project, and the
    project's governance file narrows the relation vocabulary those documents
    may express. The hello flow uses CALLS exactly once, which makes it a
    precise fixture: with CALLS forbidden, every proposal is refused with
    SDL-E801 in the semantic phase — the verdict the merged project would get —
    and without the governance file the very same proposal is accepted, which
    is what pins the copy as the reason for the refusal.
    """
    from sdl.proposal.models import Patch, PatchAction

    patches = [
        Patch(
            target="flow.sdl.yaml:steps[greet].condition",
            action=PatchAction.ADD,
            value='name != ""',
        )
    ]

    # No ontology.yaml: the harmless proposal is accepted and merged.
    result = _run_hello_proposal(patches, None)
    assert result.accepted, result.message
    assert result.merged

    # CALLS forbidden: hello's flow uses it, so the proposal is refused.
    result = _run_hello_proposal(
        patches, "ontology:\n  forbidden_relations:\n    - CALLS\n"
    )
    assert not result.accepted
    assert result.phase == "semantic"
    assert "SDL-E801" in result.codes()


def test_a_proposal_cannot_reach_the_ontology_file() -> None:
    """The governance file is outside the proposal protocol (section 10.3).

    ``ontology.yaml`` is not an SDL document: it carries no envelope and no
    kind, so it never enters the document set, and a patch that targets it is a
    referential failure (SDL-E701), whatever the file on disk says. A project
    can only narrow its vocabulary by editing the file itself, as its
    administrator — there is no protocol path by which a proposal could widen
    or dissolve the governance boundary.
    """
    from sdl.proposal.models import Patch, PatchAction

    patches = [
        Patch(
            target="ontology.yaml:ontology.forbidden_relations",
            action=PatchAction.REMOVE,
        )
    ]
    result = _run_hello_proposal(
        patches, "ontology:\n  forbidden_relations:\n    - CALLS\n"
    )
    assert not result.accepted
    assert result.phase == "referential"
    assert "SDL-E701" in result.codes()


def test_a_malformed_ontology_file_refuses_every_proposal() -> None:
    """A broken governance file is fail-closed: no proposal merges (section 10.2).

    An invented relation in ``ontology.yaml`` is SDL-E800 at the document
    boundary, and the semantic simulation runs on a shadow copy that carries the
    governance file, so every proposal against the project is refused until an
    administrator repairs the file. The protocol does not paper over a broken
    boundary.
    """
    from sdl.proposal.models import Patch, PatchAction

    patches = [
        Patch(
            target="flow.sdl.yaml:steps[greet].condition",
            action=PatchAction.ADD,
            value='name != ""',
        )
    ]
    result = _run_hello_proposal(
        patches, "ontology:\n  forbidden_relations:\n    - MAGIC_CONNECTS\n"
    )
    assert not result.accepted
    assert "SDL-E800" in result.codes()


CHECKS = [
    test_the_closed_vocabulary_holds_exactly_five_relations,
    test_every_relation_is_categorised_and_typed,
    test_the_vocabulary_endpoint_kinds_are_real_symbol_kinds,
    test_the_bridge_recognises_the_controlled_edge_kinds,
    test_the_endpoint_check_accepts_declared_endpoints,
    test_the_endpoint_check_rejects_undeclared_endpoints,
    test_the_endpoint_check_ignores_structural_edges,
    test_the_ontology_checker_reports_e803,
    test_the_ontology_checker_is_silent_on_a_valid_graph,
    test_the_architecture_checker_narrows_only_the_depends_on_relation,
    test_the_examples_produce_only_declared_relations,
    test_the_pipeline_is_silent_on_the_examples,
    test_the_project_ontology_loader_accepts_a_narrowing_document,
    test_the_project_ontology_loader_rejects_an_invented_relation,
    test_the_project_ontology_loader_rejects_widening_attempts,
    test_the_project_ontology_loader_rejects_a_malformed_shape,
    test_a_missing_ontology_file_is_valid,
    test_the_ontology_checker_reports_forbidden_relations,
    test_the_pipeline_enforces_the_project_ontology,
    test_validate_path_reports_ontology_document_errors,
    test_the_proposal_protocol_enforces_the_project_ontology,
    test_a_proposal_cannot_reach_the_ontology_file,
    test_a_malformed_ontology_file_refuses_every_proposal,
]


def run_all() -> bool:
    print("=== SDL ONTOLOGY TEST ===")
    failures = 0
    for check in CHECKS:
        name = check.__name__
        try:
            check()
        except AssertionError as error:
            failures += 1
            print(f"{name} | FAIL | {error}")
        except Exception as error:  # noqa: BLE001 - a broken check must not abort the run
            failures += 1
            print(f"{name} | ERROR | {type(error).__name__}: {error}")
        else:
            print(f"{name} | PASS")
    print()
    print(f"{len(CHECKS) - failures}/{len(CHECKS)} checks passed")
    return failures == 0


if __name__ == "__main__":
    raise SystemExit(0 if run_all() else 1)