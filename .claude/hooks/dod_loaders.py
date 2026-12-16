"""dod_loaders: load sibling hook modules by path for dod-stop-gate.py (imported by it)."""
import importlib.util
import sys
from pathlib import Path


def context_at_warn_line(path):
    """True when context is at/above CK_CONTEXT_WARN (G-010). Never raises."""
    try:
        script = Path(__file__).resolve().parent / "context-budget-gate.py"
        spec = importlib.util.spec_from_file_location("_ck_context_budget", script)
        if spec is None or spec.loader is None:
            return False
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        size = mod._context_size(path)
        return size is not None and size >= mod._threshold("CK_CONTEXT_WARN", mod.DEFAULT_WARN)
    except Exception:
        return False


def load_reflection():
    """The sibling reflection.py module (learning check only), or None. Never raises."""
    try:
        script = Path(__file__).resolve().parent / "reflection.py"
        spec = importlib.util.spec_from_file_location("_ck_reflection", script)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_ck_reflection"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None
