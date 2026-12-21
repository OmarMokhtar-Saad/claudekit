"""A foreign top-level `tests` package must not shadow this repo's `tests/` (see _tests_pin.py)."""

import importlib
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
from _tests_pin import pin_tests_package

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent


def _ours(module) -> list:
    return [Path(p).resolve() for p in module.__path__]


@pytest.fixture
def restore_tests_modules():
    saved = {k: v for k, v in sys.modules.items() if k == "tests" or k.startswith("tests.")}
    attrs = []
    for name, mod in saved.items():
        for child, cmod in saved.items():
            if child.startswith(name + ".") and "." not in child[len(name) + 1 :]:
                attrs.append((mod, child[len(name) + 1 :], cmod))
    yield
    for k in [k for k in sys.modules if k == "tests" or k.startswith("tests.")]:
        del sys.modules[k]
    sys.modules.update(saved)
    for mod, attr, cmod in attrs:
        setattr(mod, attr, cmod)
    importlib.invalidate_caches()


def _child_env(extra_path: Path) -> dict:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST") and not k.startswith("PYTEST_XDIST_")
    }
    env["PYTHONPATH"] = str(extra_path)
    return env


def _make_foreign(tmp_path: Path) -> Path:
    foreign = tmp_path / "foreign"
    (foreign / "tests").mkdir(parents=True)
    (foreign / "tests" / "__init__.py").write_text('MARK = "foreign"\n')
    return foreign


def test_tests_package_is_ours():
    assert _ours(sys.modules["tests"]) == [TESTS]
    mod = importlib.import_module("tests.queue_flow.helpers.fakes")
    assert TESTS in Path(mod.__file__).resolve().parents


def test_pin_replaces_a_foreign_module(tmp_path, restore_tests_modules):
    foreign = types.ModuleType("tests")
    foreign.__path__ = [str(tmp_path)]
    sys.modules["tests"] = foreign
    sys.modules["tests.stale"] = types.ModuleType("tests.stale")
    pin_tests_package()
    assert _ours(sys.modules["tests"]) == [TESTS]
    assert "tests.stale" not in sys.modules


def test_pin_keeps_a_good_module_and_its_submodules(restore_tests_modules):
    sub = importlib.import_module("tests.queue_flow.helpers.fakes")
    pkg = sys.modules["tests"]
    pkg.sentinel = 1
    sub.sentinel = 2
    pin_tests_package()
    pin_tests_package()
    assert sys.modules["tests"] is pkg
    assert pkg.sentinel == 1
    assert sys.modules["tests.queue_flow.helpers.fakes"] is sub
    assert sub.sentinel == 2


def test_foreign_package_really_shadows_a_namespace_tests(tmp_path):
    foreign = _make_foreign(tmp_path)
    out = subprocess.run(
        [sys.executable, "-c", "import tests; print(tests.__file__)"],
        cwd=ROOT,
        env=_child_env(foreign),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    assert str(foreign) in out.stdout


def test_plain_pytest_resolves_our_tests_with_a_foreign_package_present(tmp_path):
    foreign = _make_foreign(tmp_path)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    target = str(ROOT / "tests/queue_flow/test_workid.py")
    out = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--rootdir",
            str(ROOT),
            "-p",
            "no:cacheprovider",
            "-q",
            target,
        ],
        cwd=cwd,
        env=_child_env(foreign),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "passed" in out.stdout
