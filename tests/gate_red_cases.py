"""Red-proof cases: one known-bad fixture per blocking hook, and the allow-list of the rest.

``PROOFS`` maps hook file -> (payload, env, expected stderr substring). ``ALLOWED`` maps a
hook that cannot be proven red from a bare payload yet -> why. ``ALLOWED`` is shrink-only:
the meta-test fails when a listed hook gains a proof.
"""

MALFORMED = "{not valid json"
STRICT = {"ECC_HOOK_PROFILE": "strict"}
EDIT_ESLINT = {"tool_name": "Edit", "tool_input": {"file_path": "eslint.config.js"}}
BIG_COMMAND = {"tool_name": "Bash", "tool_input": {"command": "z" * 9000}}
SHORT_BRIEF = {"tool_name": "Agent", "tool_input": {"prompt": "do it"}}
SETTINGS_WRITE = {"tool_name": "Bash", "tool_input": {"command": "echo x > .claude/settings.json"}}
REDO_BRIEF = {"tool_name": "Agent", "tool_input": {"prompt": "Retry the failed migration task."}}

PROOFS = {
    "block-no-verify.sh": ({"command": "git commit --no-verify -m x"}, None, "BLOCKED"),
    "config-protection.sh": (EDIT_ESLINT, None, "CONFIG PROTECTION"),
    "command-guard.sh": ({"command": "rm -rf /"}, STRICT, "command-guard"),
    "bash-payload-gate.py": (BIG_COMMAND, None, "ceiling"),
    "brief-contract-gate.py": (SHORT_BRIEF, STRICT, "## Objective"),
    "retry-receipt-gate.py": (REDO_BRIEF, None, "retry-receipt-gate"),
    "shell-write-gate.py": (SETTINGS_WRITE, None, None),
    # Fail-closed proof: the payload cannot be parsed, so the gate must refuse.
    "checkpoint-gate.sh": (MALFORMED, None, "could not parse"),
    "commit-quality.sh": (MALFORMED, None, "could not parse"),
    "plan-gate.sh": (MALFORMED, None, "could not parse"),
    "concurrency-guard.py": (MALFORMED, None, "fail-closed"),
    "test-protect-gate.py": (MALFORMED, None, "could not parse"),
}

ALLOWED = {
    "context-budget-gate.py": "needs a transcript file sized past the budget",
    "dispatch.sh": "dispatcher; blocks only through the hooks it runs, which are proven above",
    "panel-guard.py": "needs a review-panel state fixture",
    "read-window-guard.py": "needs a file larger than the read window",
    "reflection-gate.py": "needs a session ledger with open findings",
    "review-round-cap.py": "needs a review-round counter at the cap",
    "team-edit-gate.py": "needs a two-session team lock fixture",
    "delegate-nudge.py": "exit 2 only past a delegation-count state file",
    "dod-stop-gate.py": "needs a transcript file with an edit and no passing receipt",
}
