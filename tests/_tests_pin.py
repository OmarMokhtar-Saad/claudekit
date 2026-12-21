"""Pin the `tests` package to this checkout's `tests/` directory.

Why: our `tests/` has no `__init__.py`, so it is a PEP 420 namespace package. A regular `tests`
package anywhere on `sys.path` (some wheels ship a top-level `tests`) beats a namespace package, so
plain `pytest` (cwd not the repo root) could resolve `tests` to the foreign one and every
`from tests.queue_flow...` import failed. Cost: a plugin that imported a foreign `tests` earlier
loses that `sys.modules` entry (none is known).
"""

import importlib
import sys
import types
from pathlib import Path


def pin_tests_package() -> None:
    here = Path(__file__).resolve().parent
    current = sys.modules.get("tests")
    if current is not None:
        if [Path(p).resolve() for p in getattr(current, "__path__", [])] == [here]:
            return
    for name in [m for m in sys.modules if m == "tests" or m.startswith("tests.")]:
        del sys.modules[name]
    pkg = types.ModuleType("tests")
    pkg.__path__ = [str(here)]  # type: ignore[attr-defined]
    pkg.__package__ = "tests"
    sys.modules["tests"] = pkg
    importlib.invalidate_caches()
