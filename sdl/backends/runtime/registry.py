"""The registry of the SDL runtime.

The runtime never imports an implementation itself. It asks the registry for
the callable a step names, and the registry resolves that name through the
bindings of the project.

The registry can be filled in two ways:

* from the specification, with :meth:`Registry.from_project`, which imports
  the source file an implementation declares;
* by hand, with :meth:`Registry.register`, which is what a test or an
  application does when it provides its own implementation.

A source that cannot be imported is not silently skipped. The registry
records a diagnostic (:data:`Registry.diagnostics`, ``SDL-E608``) with the
reason, because the alternative is a step that fails much later with
"nothing is registered", which says nothing about the real cause.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from sdl.backends.runtime.errors import UnknownTargetError
from sdl.diagnostics import ERROR, Diagnostic


@dataclass
class LoadProblem:
    """Why a source the project declares could not be loaded."""

    #: The source as the project names it, which is what the user knows.
    file: str
    #: The reason, as a clause that reads after the file.
    reason: str


class Registry:
    """Holds the callables a flow names."""

    def __init__(self) -> None:
        self._items: Dict[str, Any] = {}
        #: The sources of the project that could not be loaded. Empty for
        #: a registry built by hand, and empty when every declared source
        #: imported. A problem here means a step that needs it will fail,
        #: so the run command refuses to start and says why.
        self.diagnostics: list[Diagnostic] = []

    def register(self, name: str, implementation: Any) -> None:
        """Register the implementation of a name."""
        self._items[name] = implementation

    def resolve(self, name: str) -> Any:
        """The implementation of a name.

        A class is instantiated the first time it is needed, and the instance
        is kept, so that a stateful implementation keeps its state.
        """
        try:
            item = self._items[name]
        except KeyError:
            raise UnknownTargetError(
                f"Nothing is registered for {name!r}. The bindings of the project "
                f"must provide it."
            ) from None
        if isinstance(item, type):
            item = item()
            self._items[name] = item
        return item

    def __contains__(self, name: str) -> bool:
        return name in self._items

    def __len__(self) -> int:
        return len(self._items)

    def names(self) -> list[str]:
        """The names that are registered, in order."""
        return sorted(self._items)

    # -- from the specification ----------------------------------------------

    @classmethod
    def from_project(cls, graph: Any, root: Path) -> "Registry":
        """Build the registry of a project from its canonical IR.

        An implementation declares where its realization lives, and the
        runtime imports it. A module function is looked up in a Python module
        of the same name in the project root.
        """
        from sdl.ir.edges import EdgeKind
        from sdl.ir.symbols import (
            ImplementationSymbol,
            InterfaceSymbol,
            MethodSymbol,
            ModuleSymbol,
        )

        registry = cls()
        root = Path(root).resolve()

        for symbol in graph.symbols.values():
            if isinstance(symbol, ImplementationSymbol):
                implementation, problem = _load_implementation(root, symbol)
                if problem is not None:
                    registry.diagnostics.append(
                        _problem(symbol.qualified_name, problem)
                    )
                    continue
                if implementation is None:
                    continue
                registry.register(symbol.qualified_name, implementation)
                for edge in graph.get_edges_from(symbol.id):
                    if edge.kind != EdgeKind.IMPLEMENTS:
                        continue
                    interface = graph.get_symbol(edge.target)
                    if isinstance(interface, InterfaceSymbol):
                        registry.register(interface.qualified_name, implementation)

        for symbol in graph.symbols.values():
            if not isinstance(symbol, MethodSymbol):
                continue
            if symbol.metadata.get("owner"):
                continue
            scope = symbol.metadata.get("scope")
            if not scope:
                continue
            function, problem = _load_module_function(
                root, str(scope), symbol.name
            )
            if problem is not None:
                registry.diagnostics.append(
                    _problem(symbol.qualified_name, problem)
                )
                continue
            if function is not None:
                registry.register(symbol.qualified_name, function)

        return registry


def _problem(name: str, problem: LoadProblem) -> Diagnostic:
    """The diagnostic of a source the project declares but cannot load."""
    return Diagnostic(
        phase="runtime",
        severity=ERROR,
        code="SDL-E608",
        message=(
            f"The source {problem.file!r} of {name} could not be loaded: "
            f"{problem.reason}."
        ),
        file=problem.file,
    )


def _load_implementation(
    root: Path, symbol: Any
) -> Tuple[Optional[Any], Optional[LoadProblem]]:
    """Import the realization an implementation declares.

    An implementation that declares no source has nothing to import here:
    the bindings may provide it another way, which is not a failure. A
    source in another language is out of scope of this registry, which
    imports Python, and is not a failure either - the compatibility engine
    draws the same line for the same reason.
    """
    source = symbol.metadata.get("source") or {}
    file = source.get("file")
    name = source.get("symbol")
    if not isinstance(file, str) or not isinstance(name, str):
        return None, None
    language = str(symbol.language or "").lower()
    if not file.endswith(".py") and language not in ("python", "py"):
        return None, None
    return _load_from_file(root, file, name)


def _load_module_function(
    root: Path, module: str, function: str
) -> Tuple[Optional[Any], Optional[LoadProblem]]:
    """Import a function of a module of the specification.

    The convention is a Python module of the same name in the project root.
    The functions of the module are declared in its document, so a module
    document whose file is missing leaves every one of them unresolvable:
    that is a problem to report, not a function to skip.
    """
    for candidate in (root / f"{module}.py", root / module / f"{module}.py"):
        if candidate.is_file():
            return _load_from_file(
                root.parent, str(candidate.relative_to(root.parent)), function
            )
    return None, LoadProblem(
        file=f"{module}.py",
        reason="no Python module of that name exists in the project root",
    )


def _load_from_file(
    root: Path, file: str, name: str
) -> Tuple[Optional[Any], Optional[LoadProblem]]:
    path = (Path(root) / file).resolve()
    if not path.is_file():
        return None, LoadProblem(file=file, reason="the file does not exist")
    # The module name has to be the same in every process: hash() of a
    # string is randomised by PYTHONHASHSEED, so a name built from it would
    # name the same file differently from one run to the next, and every
    # message that carries the module name with it. A digest of the path is
    # stable; the stem keeps the name readable when it shows up in a
    # message.
    digest = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:12]
    module_name = f"sdl_runtime_{path.stem}_{digest}"
    cached = sys.modules.get(module_name)
    if cached is not None:
        return _defined(cached, file, name)
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            return None, LoadProblem(
                file=file, reason="no import spec could be built for the file"
            )
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    except Exception as error:
        # The import of an implementation runs its top level, so anything
        # can happen here - a missing dependency, a syntax error, a module
        # that raises on import. The old code swallowed it and the step
        # failed later with "nothing is registered for X". The reason is
        # reported instead, with the exception that caused it.
        sys.modules.pop(module_name, None)
        return None, LoadProblem(
            file=file,
            reason=f"importing the file raised {type(error).__name__}: {error}",
        )
    return _defined(module, file, name)


def _defined(
    module: Any, file: str, name: str
) -> Tuple[Optional[Any], Optional[LoadProblem]]:
    """The named attribute of an imported module, or why it is not there."""
    value = getattr(module, name, None)
    if value is None:
        return None, LoadProblem(
            file=file, reason=f"the module does not define {name!r}"
        )
    return value, None
