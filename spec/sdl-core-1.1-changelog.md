# SDL Core 1.1 — Changelog against Core 1.0

This file records every normative difference between the frozen Core 1.0
specification (`spec/sdl-core-1.0.md`) and the current Core 1.1 specification
(`spec/sdl-core-1.1.md`).

Core 1.1 is **additive**. Every rule, shape and diagnostic of Core 1.0 is
inherited unchanged; Core 1.1 adds exactly one feature: the ontology layer of
section 10, a controlled vocabulary of architectural relation kinds enforced as
a governance boundary. A document that declares `sdl: "1.0"` remains valid.

## 1. Normative changes

| # | Section | Change | Rationale |
| :--- | :--- | :--- | :--- |
| N1 | New §10 "Ontology: Controlled Relation Vocabulary" | Added. Defines the closed relation vocabulary (`DEPENDS_ON`, `IMPLEMENTS`, `CALLS` — architectural; `RETURNS`, `HAS_PARAMETER` — signature-level), each relation stated by its category, source kind, target kind and semantics; the closedness rules; and the project `ontology.yaml` that may only narrow the vocabulary. | The relation kinds listed illustratively in §9.2.2 were an unenforced list. The ontology layer makes the vocabulary normative and a governance boundary, so an architectural layer cannot invent a relation kind and a project cannot widen the language. |
| N2 | §0, §2.1, §6.1.1, §6.2.1, §8.2 | `sdl: "1.0"` → `sdl: "1.1"` in all envelope examples of the specification. | Rule 1.1 of `spec/VERSIONING.md`: the envelope version equals the Core version. |
| N3 | Title block | "SDL Core 1.0" → "SDL Core 1.1"; a lineage note records that Core 1.1 extends Core 1.0 and that `"1.0"` documents remain valid. | Lineage must be visible in the specification itself, not only in the version history. |
| N4 | §8.4, phase 4 (Semantic Simulation) | "any rule from 0.2 or 1.0" → "any rule from 0.2, 1.0 or 1.1 — including the ontology of section 10". | The semantic simulation now enforces the ontology (§10); the frozen Core 1.0 text predates it. |
| N5 | §8.5 | The administrator's identity comes from outside the proposal document — a proposal with `approve: true` and no identified administrator is refused (`SDL-E706`) — and every merge writes an audit record of the decision beside the project. | `approve: true` inside the document is written by the proposer, so it cannot vouch for itself. A governance system must be able to say who approved what, and that record must outlive the proposal file. |

## 2. The closed relation vocabulary (§10.1)

The five relations of the vocabulary are exactly the five architectural and
signature relations of the Canonical IR (§9.2.2), now normative and categorised:

| Relation | Category | Source → Target | Semantics |
| :--- | :--- | :--- | :--- |
| `DEPENDS_ON` | architectural | Module → Module | The source module requires the target module to be present and correct. A structural dependency; it does not imply a runtime call. |
| `IMPLEMENTS` | architectural | Implementation → Interface | The source implementation realises the contract of the target interface. |
| `CALLS` | architectural | Method / Flow-step → Method | The source invokes the target at runtime. |
| `RETURNS` | signature | Method → Type | The target type is the declared return type of the source method. |
| `HAS_PARAMETER` | signature | Method → Type | The target type is the declared type of a parameter of the source method. |

The implementation records these facts once, in `sdl/ontology/vocabulary.py`,
and the specification repeats them verbatim. The two sources must agree; the
vocabulary module is the machine-verifiable one.

## 3. Closedness (§10.2)

1. A relation kind outside the vocabulary does not exist; using one is a hard
   error (`SDL-E800`).
2. A relation kind used with a source or target kind §10.1 does not allow is a
   hard error (`SDL-E803`).
3. A project may narrow the vocabulary (forbid relations) but never widen it;
   widening is a hard error (`SDL-E802`), and a forbidden relation in use is
   `SDL-E801`.
4. Changing the closed vocabulary itself — adding, removing or renaming a
   relation kind, or changing its category, source or target — is a change to a
   *defined vocabulary* and requires a **Major** Core bump. Adding functionality
   that does not change the vocabulary is a **Minor** bump. The two axes are
   kept strictly separate.

The diagnostic family `SDL-E8xx` is new in Core 1.1 and is registered in
`sdl/diagnostics.py` (`CODES_1_1`).

## 4. The project ontology document (§10.3)

A project may declare an `ontology.yaml` listing the relation kinds it forbids.
It can only narrow the closed vocabulary; it can never extend it. A missing
file means "Core vocabulary, no prohibitions" and is valid — not an error. The
project ontology is validated against the Canonical IR, never against raw YAML
text, in keeping with the rest of the toolchain. The exact document shape — one
`ontology:` key, one `forbidden_relations:` key, a list of names from the table
of §10.1 — is normative in §10.3; any other key is an `SDL-E802` widening
attempt and an unknown relation name is an `SDL-E800` closedness violation. The
implementation is `sdl/ontology/project_ontology.py`.

The governance boundary is enforced at every entry point: `validate_path`
reports the document-level rules of the file beside the project document, and
the proposal protocol's semantic simulation runs on a shadow copy that carries
the file, so a proposal that would leave the project using a forbidden
relation is refused with `SDL-E801` — the verdict the merged project would
get. The file itself is outside the protocol by construction: it carries no
envelope and no `kind`, never enters the document set, and a patch that
targets it is a referential failure (`SDL-E701`).

## 5. What did **not** change

Sections 0–9 of the specification text are the Core 1.0 text, with the envelope
examples and the version labels updated (N2, N3) and the lineage note added.
No rule was weakened, reordered or reworded. `spec/sdl-core-1.0.md` stays
frozen and is not edited.

## 6. Artifacts added by 1.1

| Artifact | Purpose |
| :--- | :--- |
| `spec/sdl-core-1.1.md` | The current Core 1.1 specification. |
| `sdl/schema/sdl-1.1.schema.json` | JSON Schema 2020-12 for Core 1.1 documents; identical in shape to the 1.0 schema, envelope `"1.1"`. |
| `sdl/ontology/` | The ontology layer: the closed relation vocabulary (`vocabulary.py`), the IR bridge (`ir_relations.py`), the project document loader (`project_ontology.py`), and the Semantic Firewall check (`sdl/validation/ontology_checker.py`). |
| `conformance/1.1/` | The Core 1.1 conformance suite: the document-level rules of §10.3 (`SDL-E800`, `SDL-E802`), the YAML subset applied to the governance file (`SDL-E102`), and a well-formed narrowing that validates cleanly. The frozen `conformance/1.0/` suite is untouched. |

The validation report schema is not versioned: its substance is version-agnostic,
so no `sdl-1.1.validation.schema.json` is added.