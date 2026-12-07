"""The signature contract of specification section 5.2, as one rule.

Two callers ask the same question about a signature:

* the proposal policy (:mod:`sdl.proposal.policy`) compares two versions of a
  document, from the type expressions as they are written, before the project
  is compiled;
* the compatibility checker (:mod:`sdl.validation.compatibility`) compares an
  interface with an implementation, from the resolved types of the IR.

Both ask whether the second signature remains valid for a client written
against the first one, so the question is answered once, here. The rule does
not know how a type is written: it is given the operations it needs — input
compatibility, output compatibility and, for a new parameter, optionality —
over whatever representation the caller holds. Section 5.2 used to be
implemented twice, once per representation, and the two could drift apart;
they now share this function and only the preparation of its inputs differs.

Section 5.2:

* **a parameter the client supplied is gone** — the names must be identical;
* **a parameter accepts less than it did** — input contravariance: every
  value the old parameter accepted must still be accepted by the new one;
* **a parameter was added that the client cannot omit** — a new input the
  caller may not supply breaks every existing call;
* **the output is no longer what the client expected** — output covariance:
  the new output must still be usable where the old one was expected.

The findings are returned rather than a single verdict, so each caller can
report them in its own vocabulary: the policy as one violation of section
4.3, the compatibility checker as one diagnostic per parameter.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, TypeVar

T = TypeVar("T")

#: A parameter the first signature had and the second one does not.
MISSING = "missing"

#: A parameter that accepts less than it did.
NARROWED = "narrowed"

#: A parameter the second signature added and the caller may not omit.
REQUIRED = "required"

#: An output that is no longer assignable to the one the client expected.
OUTPUT = "output"


@dataclass(frozen=True)
class SignatureFinding:
    """One way a signature stopped honouring section 5.2."""

    rule: str
    parameter: str | None = None


def input_findings(
    before_inputs: Mapping[str, T],
    after_inputs: Mapping[str, T],
    *,
    input_compatible: Callable[[T, T], bool],
    optional: Callable[[T], bool] | None = None,
) -> list[SignatureFinding]:
    """The input rules of section 5.2: presence, contravariance, addition.

    ``input_compatible(old, new)`` answers whether a value the old parameter
    accepted is still accepted by the new one. ``optional(new)`` answers
    whether a new parameter is one the caller may omit. Without an
    ``optional`` check a new parameter is judged as one the caller cannot
    omit: a rule that cannot be checked must not be assumed to hold.
    """
    findings: list[SignatureFinding] = []
    for parameter, old in before_inputs.items():
        new = after_inputs.get(parameter)
        if new is None:
            findings.append(SignatureFinding(MISSING, parameter))
        elif not input_compatible(old, new):
            findings.append(SignatureFinding(NARROWED, parameter))
    for parameter, new in after_inputs.items():
        if parameter in before_inputs:
            continue
        if optional is None or not optional(new):
            findings.append(SignatureFinding(REQUIRED, parameter))
    return findings


def output_findings(
    before_output: T | None,
    after_output: T | None,
    *,
    output_compatible: Callable[[T, T], bool],
) -> list[SignatureFinding]:
    """The output rule of section 5.2: covariance.

    A first signature that declares no output gives the client nothing to
    expect, so there is nothing to break. A second signature that declares
    none, where the first one did, breaks the expectation.
    """
    if before_output is None:
        return []
    if after_output is None or not output_compatible(after_output, before_output):
        return [SignatureFinding(OUTPUT)]
    return []


def signature_findings(
    before_inputs: Mapping[str, T],
    before_output: T | None,
    after_inputs: Mapping[str, T],
    after_output: T | None,
    *,
    input_compatible: Callable[[T, T], bool],
    output_compatible: Callable[[T, T], bool],
    optional: Callable[[T], bool] | None = None,
) -> list[SignatureFinding]:
    """Every way the second signature breaks the contract of section 5.2."""
    findings = input_findings(
        before_inputs,
        after_inputs,
        input_compatible=input_compatible,
        optional=optional,
    )
    findings.extend(
        output_findings(before_output, after_output, output_compatible=output_compatible)
    )
    return findings
