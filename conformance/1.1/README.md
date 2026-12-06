# SDL Core 1.1 Conformance Suite

This suite proves that the SDL Core 1.1 document layers enforce the rules of
`spec/sdl-core-1.1.md` that 1.1 **adds** to Core 1.0: the project ontology
(specification section 10). Core 1.1 is additive over Core 1.0, so the
inherited document layers stay proven by the frozen `conformance/1.0/` suite,
and this suite carries only the new rules.

Run it with:

```powershell
python -m sdl.cli.validate --cases conformance/1.1/cases.yaml
```

## Layout

```
cases.yaml                        the manifest
valid/ontology-narrowing/          a project whose governance file narrows
invalid/ontology/                  the project ontology rules (section 10.3)
invalid/ontology/invented-relation/    a relation outside the vocabulary (SDL-E800)
invalid/ontology/widening-key/         a key that widens the shape (SDL-E802)
invalid/ontology/non-mapping-root/      a root that is not a mapping (SDL-E802)
invalid/ontology/flow-style/             the YAML subset still applies (SDL-E102)
```

Each case is a project document next to its `ontology.yaml`. The governance
file is discovered beside the document it governs (`find_ontology`), and its
document-level diagnostics are reported under the phase of the rule that fired.

## Rules covered

| Spec section | Rule | Code |
| :--- | :--- | :--- |
| 10.3 | A relation name outside the closed vocabulary is refused | `SDL-E800` |
| 10.3 | Any shape that widens the narrowing-only contract is refused | `SDL-E802` |
| 0.2 §2 | The governance file is parsed with the same YAML subset | `SDL-E102` |
| 10.3 | A missing governance file is the Core default, not an error | (no diagnostic) |

The valid case is the other half of the last row: a well-formed narrowing —
`forbidden_relations` listing only names from the closed vocabulary —
validates cleanly, which is what a project may do to the vocabulary.

## Not covered here

Two diagnostics of the ontology layer are rules of the canonical IR, not of a
document, so they are proven by `tests/` rather than by a document case here:

* `SDL-E801` — a forbidden relation in use. The check judges the typed
  relations of the compiled IR (correction D), never the YAML text, and it
  runs on the Semantic Firewall's shadow copy during the semantic simulation
  of the proposal protocol. See `tests/test_ontology.py` and the recipes in
  `tests/recipes.py`.
* `SDL-E803` — a relation kind used with an invalid source or target kind.
  The endpoint check needs the symbol graph. See `tests/test_ontology.py`.

The governance file is also outside the proposal protocol by construction: it
carries no envelope and no `kind`, so it never enters the document set, and a
patch that targets it is refused with `SDL-E701` in the referential phase.
That boundary is pinned by `tests/test_ontology.py`.