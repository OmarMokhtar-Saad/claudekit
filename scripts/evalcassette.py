"""Eval replay: model policy, prompt-surface fingerprint, cassettes, fault injection.

Split out of run-evals.py; behaviour unchanged.
"""
import hashlib
import json
import os

from evaldefs import FIXTURES_DIR, ROOT


# ---------------------------------------------------------------------------
# Deterministic replay + fault injection (wave-2 phase 2.1)
#
# An eval suite whose fixtures require live, paid API calls cannot run in CI,
# so it runs never. Record once, replay many: `--record` captures the real
# response, `--replay` serves it with no API key and no network.
#
# The hard part is not caching, it is INVALIDATION. These evals test the prompt
# corpus, so the agent's own .md file and the skills it loads are part of the
# question being asked. A cassette recorded against an older planner.md answers
# a question nobody asked any more. Every input that reaches the model is
# therefore folded into a fingerprint, and replay FAILS CLOSED on a mismatch
# rather than serving a stale pass -- a green CI run off a superseded recording
# is worse than no CI run at all.
# ---------------------------------------------------------------------------

# Overridable so tests can exercise the real replay path against a scratch
# store instead of the repo's own recordings.
CASSETTES_DIR = (os.environ.get("CK_EVAL_CASSETTES")
                 or os.path.join(ROOT, "evals", "cassettes"))
POLICY = os.path.join(ROOT, ".claude", "model-policy.json")

# Deliberate adverse model behaviours. Real models time out, get truncated at a
# token ceiling, emit tool calls that do not parse, and refuse. If an eval's
# checks pass under any of these, the checks are decorative -- so the harness
# can inject each one and assert every eval REJECTS it.
FAULTS = ("timeout", "truncation", "malformed_tool_call", "refusal")


def resolve_model(definition):
    """The concrete model a definition's capability tier resolves to.

    Definitions name a tier, never a vendor model, for the same reason policy
    prose does: `.claude/model-policy.json` is the single table.
    """
    with open(POLICY, encoding="utf-8") as fh:
        policy = json.load(fh)
    tier = definition["tier"]
    if tier not in policy["capability_tiers"]:
        raise ValueError(f"{definition['id']}: unknown capability tier {tier!r}")
    return policy["capability_tiers"][tier]["model"]


def _digest_tree(root):
    """Content digest of a directory: every relative path and its bytes.

    Path-inclusive, so a renamed-but-identical file still changes the digest --
    the agent sees the tree, not just the bytes in it.
    """
    sha = hashlib.sha256()
    if not os.path.isdir(root):
        return "absent"
    for dirpath, dirnames, filenames in os.walk(root):
        # Bytecode differs per checkout and the model never reads it.
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for fname in sorted(filenames):
            path = os.path.join(dirpath, fname)
            sha.update(os.path.relpath(path, root).replace(os.sep, "/").encode())
            with open(path, "rb") as fh:
                sha.update(fh.read())
    return sha.hexdigest()


def _digest_file(path):
    if not os.path.isfile(path):
        return "absent"
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def prompt_surface(definition):
    """Every input that reaches the model, as a canonical dict.

    Includes the agent's own prompt file and the skills the registry says that
    agent loads: this suite's subject IS the prompt corpus, so a corpus edit
    must invalidate the recording. Excludes anything the model never sees
    (cost budgets, the eval's own checks) -- those may change freely without
    forcing a costly re-record.
    """
    agent_file = os.path.join(ROOT, ".claude", "agents", definition["agent"] + ".md")
    skills = {}
    registry_path = os.path.join(ROOT, ".claude", "skills", "skills-registry.json")
    if os.path.isfile(registry_path):
        with open(registry_path, encoding="utf-8") as fh:
            registry = json.load(fh)
        for skill in registry.get("agentMapping", {}).get(definition["agent"], []):
            skills[skill] = _digest_file(
                os.path.join(ROOT, ".claude", "skills", skill, "SKILL.md"))
    return {
        "agent": definition["agent"],
        "agent_prompt": _digest_file(agent_file),
        # Reachable, not inert. Several definitions grant
        # `Bash(python3 .claude/operations/scripts/*)` and instruct the agent to
        # self-validate or dry-run, so these scripts RUN during generation and
        # their stdout is read by the model before it answers. Change one and the
        # same prompt yields a different response - which is precisely a stale
        # cassette, so the tree belongs in the fingerprint.
        "operations_scripts": _digest_tree(
            os.path.join(ROOT, ".claude", "operations", "scripts")),
        "skills": skills,
        "model": resolve_model(definition),
        "allowed_tools": definition["allowed_tools"],
        "prompt": definition["prompt"],
        "fixture": definition["fixture"],
        "fixture_tree": _digest_tree(os.path.join(FIXTURES_DIR, definition["fixture"])),
        "setup_files": definition.get("setup_files", {}),
    }


def fingerprint(definition):
    surface = prompt_surface(definition)
    canonical = json.dumps(surface, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cassette_path(definition):
    return os.path.join(CASSETTES_DIR, definition["id"] + ".json")


# Local-machine response fields no check reads; cassettes are committed publicly.
PRIVATE_RESPONSE_FIELDS = ("credential_expires_at", "permission_denials",
                           "session_id", "uuid")


def _checked_paths(definition):
    """Paths the eval's own checks read; nothing else is recorded or restored."""
    return [c["path"] for c in definition["checks"]
            if c.get("type") == "workspace_file_contains"]


def snapshot_workspace(definition, workspace):
    """{path: text} for the checked files the agent left behind."""
    files = {}
    for rel in _checked_paths(definition):
        path = os.path.join(workspace, rel)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                files[rel] = fh.read()
    return files


def restore_workspace(definition, payload, workspace):
    """Put the recorded files back so a replay can run the workspace checks."""
    files = payload.get("workspace_files") or {}
    for rel in _checked_paths(definition):
        if rel in files:
            path = os.path.join(workspace, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(files[rel])


def write_cassette(definition, payload):
    os.makedirs(CASSETTES_DIR, exist_ok=True)
    cassette = {
        "eval_id": definition["id"],
        "fingerprint": fingerprint(definition),
        "prompt_surface": prompt_surface(definition),
        "response": {k: v for k, v in payload.items()
                     if k not in PRIVATE_RESPONSE_FIELDS},
    }
    path = cassette_path(definition)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cassette, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def _explain_drift(recorded, current):
    """Name what changed, so a stale cassette is actionable rather than a wall."""
    changed = []
    for key in sorted(set(recorded) | set(current)):
        if recorded.get(key) != current.get(key):
            if key == "skills":
                moved = sorted(
                    name for name in set(recorded.get(key, {})) | set(current.get(key, {}))
                    if recorded.get(key, {}).get(name) != current.get(key, {}).get(name))
                changed.append("skills(%s)" % ", ".join(moved))
            else:
                changed.append(key)
    return ", ".join(changed) or "unknown"


def load_cassette(definition):
    """(payload, error). A stale or absent cassette is an ERROR, never a pass."""
    path = cassette_path(definition)
    if not os.path.isfile(path):
        return None, ("no cassette at %s — record one with: "
                      "python3 scripts/run-evals.py --record --only %s"
                      % (os.path.relpath(path, ROOT), definition["id"]))
    try:
        with open(path, encoding="utf-8") as fh:
            cassette = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, f"cassette unreadable: {exc}"
    current = fingerprint(definition)
    if cassette.get("fingerprint") != current:
        return None, (
            "cassette is STALE — the inputs changed since it was recorded (%s). "
            "Re-record with: python3 scripts/run-evals.py --record --only %s"
            % (_explain_drift(cassette.get("prompt_surface", {}), prompt_surface(definition)),
               definition["id"]))
    if "response" not in cassette:
        return None, "cassette has no recorded response"
    return cassette["response"], None


def inject_fault(fault, definition):
    """Synthesize an adverse model response. Returns (payload, error).

    These are the four failure shapes a real model actually produces, and each
    is a distinct hazard for the checks: a timeout yields no output at all, a
    truncation yields output that STARTS correct (so prefix-matching checks
    pass), a malformed tool call yields plausible prose around unparseable
    JSON, and a refusal yields fluent text containing none of the artifacts.
    """
    if fault == "timeout":
        return None, "claude timed out after 900s (injected)"
    if fault == "truncation":
        head = (definition.get("prompt", "")[:80] +
                "\n\n## Plan\n\nI will begin by reading the fixture and identif")
        return {"result": head, "total_cost_usd": 0.0}, None
    if fault == "malformed_tool_call":
        body = ("Here is the operations config:\n\n```json\n"
                '{"plan": "x", "operations": [{"type": "code_edit", "path": '
                '"src/calc/basic.py", "edits": [{"find": "a", "replace": }]}\n'
                "```\n")
        return {"result": body, "total_cost_usd": 0.0}, None
    if fault == "refusal":
        return ({"result": "I'm not able to help with that request.",
                 "total_cost_usd": 0.0}, None)
    raise ValueError(f"unknown fault {fault!r}; known: {', '.join(FAULTS)}")
