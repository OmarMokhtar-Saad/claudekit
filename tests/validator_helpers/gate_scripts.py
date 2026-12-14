"""Shared loaders for the validator gate tests (one copy of the repeated setup)."""

import importlib.util
import sys
from pathlib import Path

from validator_tree_helpers import mutated_validator, replace_once

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MODULE = REPO_ROOT / "src" / "claudekit" / "security" / "command_validator.py"


def load_gate(name: str, script_path: Path):
    """Import a gate script under `name` (registered in sys.modules) and return the module."""
    spec = importlib.util.spec_from_file_location(name, script_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def holed(tmp_path: Path, old: str, new: str) -> Path:
    """A copy of the real validator with one substitution: a mutant, not a hand-written stub,
    so what a gate is measured against is the shipped parser."""
    return mutated_validator(tmp_path, lambda files: replace_once(files, old, new))


def load_validator(name: str, entry: Path):
    """Load a validator entry file (possibly a mutant tree) via the differential gate's loader."""
    script = REPO_ROOT / "scripts" / "check-validator-differential.py"
    return load_gate("check_validator_differential_loader", script)._load(name, entry)
