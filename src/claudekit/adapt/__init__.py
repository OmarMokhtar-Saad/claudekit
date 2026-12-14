"""`ck adapt` — configure ClaudeKit for the project it is pointed at.

This module is COMPOSITION. Profile resolution lives in :mod:`claudekit.profiles`,
the MCP budget in :mod:`claudekit.mcp`, evidence hashing in :mod:`claudekit.memory`,
the installer in ``install.sh``, and the ownership receipt in
``cli/main.py._classify_manifest``. Nothing here reimplements any of them; where a
rule already exists this file calls it and states which one.

Two ownership classes, because one rule cannot serve both
--------------------------------------------------------
An earlier design applied a single receipt rule to every file it writes. It refused
on every already-adopted project and no-op'd on every fresh one. The boundary is not
the file's NAME, it is whether the kit owns the file WHOLE or in PART:

* **Class 1 — whole-file kit-owned.** Every key in the receipt's ``files`` map minus
  the Class 2 members that are receipted. A COMPLEMENT, never an enumeration: the
  receipt walk (``install.sh``) records everything under ``.claude/`` except
  what ``install_overrides.is_unmanaged`` excludes, so any hand-written membership list drifts out of
  step with it the moment that walk changes. Drawing it as ``MANAGED_DIRS`` minus
  ``DIFF_IGNORED`` left ``settings.json``, ``local/CONSTITUTION.md``, ``profiles/**``
  and ``knowledge/issues/README.md`` receipted but in NEITHER class.
* **Class 2 — partially kit-owned.** Two receipted members
  (``local/CLAUDE.project.md``, ``hooks/config.json``) and two unreceipted artifacts
  (``.mcp.json``, the memory store). Each has a bounded mechanism: a marked region,
  a key subtree, and two APIs that already refuse before writing.

The ownership class lives HERE, in code, never in the receipt. A ``"partial": true``
flag beside the hash fails three ways: it breaks ``_classify_manifest``'s string
compare so every Class 2 file reads ``modified`` forever; ``ck uninstall --force``
ignores per-entry skips because ``removable`` is every listed path that exists; and
the installer rebuilds ``files`` from a bare walk, so any update silently discards
the flag and regains delete rights.

Fail-closed, everywhere
-----------------------
No usable receipt is a REFUSAL, not a licence. ``_load_manifest`` returns ``None`` for
an absent receipt and an unparseable one alike, so without that rule the Class 1
complement is the EMPTY set and adapt would write into a tree of entirely unknown
provenance — refusing nowhere precisely where provenance is least known.
"""
from __future__ import annotations

import os  # noqa: F401  (tests patch adapt.os.replace / adapt.os.fsync)

from .commands import DETECT_ORDER, classify_command, unsafe_to_write  # noqa: F401
from .core import (  # noqa: F401
    COMMAND_KEYS,
    PARTIAL_OWNED_RELS,
    REGION_ID,
    REGION_VERSION,
    AdaptError,
    Region,
    apply_region,
    dominant_newline,
    fenced_lines,
    find_region,
    render_region,
)
from .detection import Detection, detect, vcs_dirty  # noqa: F401
from .fileio import read_text_strict, write_atomic  # noqa: F401
from .ownership import (  # noqa: F401
    Ownership,
    apply_commands,
    classify_ownership,
    refuse_on_modified,
)
from .report import (  # noqa: F401
    DONE,
    FAILED,
    SKIPPED,
    Report,
    is_fresh,
    project_doc,
    region_body,
)
