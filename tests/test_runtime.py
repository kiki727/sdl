"""Tests of the SDL runtime.

The runtime executes the flows of a canonical IR directly. The checks prove
that it follows the specification: the order of the steps, the conditions,
the explicit data flow, the error strategies and the mandatory outputs.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from sdl.backends.runtime import Runtime
from sdl.backends.runtime.errors import MandatoryOutputError, StepFailed
from sdl.compiler import compile_project

FIXTURES = Path(__file__).parent / "fixtures"
CONDITIONAL = FIXTURES / "conditional" / "project.sdl.yaml"
PAYMENT = REPO_ROOT / "examples" / "payment_system" / "project.sdl.yaml"


class Check:
    """The Check type of the fixture."""

    def __init__(self, is_valid: bool = True) -> None:
        self.is_valid = is_valid
        self.token = "token"


class Checker:
    """The Checker interface of the fixture."""

    def __init__(self, is_valid: bool = True, fail: bool = False) -> None:
        self.is_valid = is_valid
        self.fail = fail
        self.calls = 0

    def check(self, value: str) -> Check:
        self.calls += 1
        if self.fail:
            raise RuntimeError("the check failed")
        return Check(self.is_valid)


class Describer:
    """The helper module of the fixture.

    It counts the calls, so that a test can make a particular call fail.
    """

    def __init__(self, fail_on: tuple[int, ...] = ()) -> None:
        self.calls = 0
        self.fail_on = fail_on

    def __call__(self, value: str) -> str:
        self.calls += 1
        if self.calls in self.fail_on:
            raise RuntimeError(f"the call {self.calls} failed")
        return f"described {value}"


def _runtime(checker: Checker | None = None, describe=None) -> Runtime:
    """A runtime of the fixture, with the implementations registered."""
    result = compile_project(CONDITIONAL)
    assert result.ok, result.report.as_dict()

    runtime = Runtime(result.graph)
    runtime.register("Checker", checker if checker is not None else Checker())
    runtime.register(
        "helper::describe",
        describe if describe is not None else Describer(),
    )
    return runtime


def _run(runtime: Runtime, **inputs):
    return asyncio.run(runtime.run_flow("conditional_flow", **inputs))


# ---------------------------------------------------------------------------
# The flow runs
# ---------------------------------------------------------------------------


def test_the_flow_runs() -> None:
    """A flow with every implementation registered returns its outputs."""
    outputs = _run(_runtime(), value="hello")
    assert outputs == {"description": "described hello"}, outputs


def test_the_flow_needs_its_inputs() -> None:
    """A flow refuses to run without the input it declares."""
    runtime = _runtime()
    try:
        _run(runtime)
    except TypeError as error:
        assert "value" in str(error), str(error)
    else:
        raise AssertionError("the flow ran without its input")


# ---------------------------------------------------------------------------
# The condition
# ---------------------------------------------------------------------------


def test_a_false_condition_skips_the_step() -> None:
    """A step whose condition is false does not change the state."""
    runtime = _runtime(checker=Checker(is_valid=False))
    try:
        _run(runtime, value="hello")
    except MandatoryOutputError as error:
        assert error.name == "description", error.name
    else:
        raise AssertionError("the skipped step did not fail the flow")


def test_a_true_condition_runs_the_step() -> None:
    """A step whose condition is true runs."""
    outputs = _run(_runtime(checker=Checker(is_valid=True)), value="hello")
    assert outputs == {"description": "described hello"}, outputs


# ---------------------------------------------------------------------------
# The error strategies
# ---------------------------------------------------------------------------


def test_the_fail_strategy_stops_the_flow() -> None:
    """A step without a strategy fails the flow."""
    runtime = _runtime(checker=Checker(fail=True))
    try:
        _run(runtime, value="hello")
    except StepFailed as error:
        assert "check_the_value" in str(error), str(error)
    else:
        raise AssertionError("the failing step did not fail the flow")


def test_the_ignore_strategy_continues_the_flow() -> None:
    """A step with the ignore strategy does not stop the flow.

    The third call to the helper is the step with the ignore strategy. The
    flow must go on and finish.
    """
    describer = Describer(fail_on=(3,))
    runtime = _runtime(describe=describer)
    outputs = _run(runtime, value="hello")
    assert outputs == {"description": "described hello"}, outputs
    assert describer.calls == 4, describer.calls


def test_the_retry_strategy_repeats_the_call() -> None:
    """A step with the retry policy repeats the call the number of times."""
    describer = Describer(fail_on=(1, 2, 3))
    runtime = _runtime(describe=describer)
    try:
        _run(runtime, value="hello")
    except StepFailed:
        pass
    else:
        raise AssertionError("the failing step did not fail the flow")

    # The retry policy allows three attempts, and all three failed.
    assert describer.calls == 3, f"the call was attempted {describer.calls} time(s)"


def test_the_runtime_reports_an_unknown_target() -> None:
    """A step that names something unregistered fails with a clear error."""
    from sdl.backends.runtime.errors import UnknownTargetError

    result = compile_project(CONDITIONAL)
    runtime = Runtime(result.graph)
    try:
        asyncio.run(runtime.run_flow("conditional_flow", value="hello"))
    except UnknownTargetError as error:
        assert "Checker" in str(error), str(error)
    else:
        raise AssertionError("the unknown target was not reported")


# ---------------------------------------------------------------------------
# The data flow is explicit
# ---------------------------------------------------------------------------


def test_the_data_flow_is_explicit() -> None:
    """A step receives what the mapping says, and nothing else."""

    seen = {}

    def describe(value: str) -> str:
        seen["value"] = value
        return "described"

    runtime = _runtime(describe=describe)
    _run(runtime, value="payload")
    assert seen["value"] == "payload", seen


def test_the_runtime_lists_its_flows() -> None:
    """The runtime knows which flows the project has."""
    runtime = _runtime()
    flows = runtime.flows()
    assert [flow.name for flow in flows] == ["conditional_flow"], flows


# ---------------------------------------------------------------------------
# The registry reports what it cannot load
# ---------------------------------------------------------------------------


def test_the_registry_loads_a_healthy_project_without_a_complaint() -> None:
    """A project whose sources all import produces no diagnostic.

    The report exists for the broken case, so it has to stay empty for the
    working one - a registry that cries wolf on a healthy project would be
    ignored on a broken one.
    """
    from sdl.backends.runtime.registry import Registry

    result = compile_project(PAYMENT)
    assert result.ok, result.report.as_dict()
    registry = Registry.from_project(result.graph, PAYMENT.parent)

    assert registry.diagnostics == [], [
        diagnostic.message for diagnostic in registry.diagnostics
    ]
    assert "PaymentProvider" in registry, registry.names()


def test_the_registry_reports_a_source_it_cannot_load() -> None:
    """Every reason a source cannot be loaded is a diagnostic.

    The registry used to swallow all of them: a file that is not there, an
    import that raised, a symbol the module does not define - each returned
    None, and the step that needed it failed much later with "nothing is
    registered for X", which names the symptom and not the cause. Each
    reason is reported now, with SDL-E608. A source in another language,
    which this registry does not import, is not a failure and is not
    reported - the compatibility engine draws the same line.
    """
    import tempfile

    from sdl.backends.runtime.registry import Registry
    from sdl.ir.graph import SymbolGraph
    from sdl.ir.symbols import ImplementationSymbol, SymbolId, SymbolKind

    def implementation(
        name: str, file: str | None, symbol: str = "Thing", language: str = "python"
    ) -> ImplementationSymbol:
        return ImplementationSymbol(
            id=SymbolId(f"impl::{name}"),
            kind=SymbolKind.IMPLEMENTATION,
            name=name,
            qualified_name=name,
            version="1.0.0",
            language=language,
            source_file=file,
            source_symbol=symbol,
            metadata={"source": {"file": file, "symbol": symbol}} if file else {},
        )

    with tempfile.TemporaryDirectory(prefix="sdl-registry-") as folder:
        root = Path(folder)
        (root / "broken.py").write_text(
            "import sdl_no_such_dependency_for_the_test\n\n\nclass Thing:\n    pass\n",
            encoding="utf-8",
        )
        (root / "holder.py").write_text(
            "class Other:\n    pass\n", encoding="utf-8"
        )

        graph = SymbolGraph()
        graph.add_symbol(implementation("absent_impl", "absent.py"))
        graph.add_symbol(implementation("broken_impl", "broken.py"))
        graph.add_symbol(implementation("wrong_symbol_impl", "holder.py"))
        graph.add_symbol(implementation("go_impl", "main.go", language="go"))
        graph.add_symbol(implementation("sourceless_impl", None))

        registry = Registry.from_project(graph, root)

    messages = [diagnostic.message for diagnostic in registry.diagnostics]
    assert [item.code for item in registry.diagnostics] == ["SDL-E608"] * 3, messages
    assert any("the file does not exist" in item for item in messages), messages
    assert any("ModuleNotFoundError" in item for item in messages), messages
    assert any("does not define 'Thing'" in item for item in messages), messages


def test_the_run_command_refuses_a_source_it_cannot_load() -> None:
    """The run command fails before the flow starts, with the real cause.

    An import that raises passes the validator: the engine parses the
    signatures of the implementations, it does not execute them. The runtime
    is the first to see the failure, and it used to swallow it, so the flow
    failed partway with "nothing is registered". The command now refuses
    with SDL-E608 and the exception that caused it.
    """
    import shutil
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory(prefix="sdl-run-") as folder:
        target = Path(folder) / "payment_system"
        shutil.copytree(PAYMENT.parent, target)
        source = target / "src" / "payments" / "stripe_api.py"
        source.write_text(
            "import sdl_no_such_dependency_for_the_test\n\n"
            + source.read_text(encoding="utf-8"),
            encoding="utf-8",
        )

        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "sdl",
                "run",
                str(target / "project.sdl.yaml"),
                "--flow",
                "process_customer_payment",
                "--input",
                "order_id=1",
                "--input",
                "amount=1.00",
                "--input",
                "token=tok",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )

    output = completed.stdout + completed.stderr
    assert completed.returncode == 1, output
    assert "RUN FAILED" in output, output
    assert "SDL-E608" in output, output
    assert "ModuleNotFoundError" in output, output


CHECKS = [
    test_the_flow_runs,
    test_the_flow_needs_its_inputs,
    test_a_false_condition_skips_the_step,
    test_a_true_condition_runs_the_step,
    test_the_fail_strategy_stops_the_flow,
    test_the_ignore_strategy_continues_the_flow,
    test_the_retry_strategy_repeats_the_call,
    test_the_runtime_reports_an_unknown_target,
    test_the_data_flow_is_explicit,
    test_the_runtime_lists_its_flows,
    test_the_registry_loads_a_healthy_project_without_a_complaint,
    test_the_registry_reports_a_source_it_cannot_load,
    test_the_run_command_refuses_a_source_it_cannot_load,
]


def run_all() -> bool:
    print("=== SDL RUNTIME TEST ===")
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
