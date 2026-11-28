"""Behavioral tests for .claude/hooks/reflection-gate.py.

Every test runs the real hook as a subprocess with a real JSON payload on stdin and
asserts the exit code and stderr - the only contract Claude Code honours (exit 2 +
stderr blocks; exit 1 / stdout does not). ECC_HOOK_PROFILE is forced explicitly so the
result never depends on the developer's own session profile.
"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".claude" / "hooks"
GATE = HOOKS / "reflection-gate.py"
SESSION = "gate-session-0001"


@pytest.fixture()
def env(tmp_path, reflection_env):
    """Isolated ledger, isolated hook log, isolated project root, blocking ON.

    The ledger and inbox come from `reflection_env`, which also puts them in
    `os.environ` for the in-process `ref` module and restores the caller's values on
    teardown."""
    project = tmp_path / "project"
    project.mkdir()
    return dict(
        os.environ,
        CLAUDEKIT_HOOK_LOG=str(tmp_path / "hooks.log"),
        CLAUDE_PROJECT_DIR=str(project),
        ECC_HOOK_PROFILE="standard",
    )


@pytest.fixture()
def ref(env):
    spec = importlib.util.spec_from_file_location("ck_reflection_gate_lib",
                                                  HOOKS / "reflection.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(event_name, payload, env, raw=None):
    body = raw if raw is not None else json.dumps(payload)
    return subprocess.run(
        [sys.executable, str(GATE), "--event", event_name],
        input=body, capture_output=True, text=True, env=env, timeout=60,
    )


def failure_payload(command="pytest -q tests/test_thing.py", tool_use_id=None):
    return {
        "hook_event_name": "PostToolUseFailure",
        "session_id": SESSION,
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_use_id": tool_use_id,
    }


def seed_two_failures(env):
    run("PostToolUseFailure", failure_payload("pytest -q tests/a.py", "t1"), env)
    run("PostToolUseFailure", failure_payload("pytest -q tests/b.py", "t2"), env)


# ------------------------------------------------------------ G4: failure state


class TestFailureRecording:
    def test_failure_is_persisted(self, env, ref):
        proc = run("PostToolUseFailure", failure_payload(), env)
        assert proc.returncode == 0, proc.stderr
        kinds = [e.get("kind") for e in ref.entries(SESSION)]
        assert "task-failure" in kinds

    def test_second_failure_announces_the_checkpoint_on_stdout(self, env, ref):
        seed_two_failures(env)
        proc = run("PostToolUseFailure", failure_payload("pytest -q tests/c.py", "t3"), env)
        assert proc.returncode == 0
        assert "REFLECTION CHECKPOINT PENDING" in proc.stdout

    def test_hook_path_does_not_leak_absolute_paths_or_secrets(self, env, ref):
        run("PostToolUseFailure",
            failure_payload("psql 'password=hunter2' -f /Users/someone/prod/dump.sql"),
            env)
        blob = ref.ledger_path(SESSION).read_text(encoding="utf-8")
        assert "hunter2" not in blob
        assert "/Users/someone" not in blob
        assert "dump.sql" not in blob

    def test_missing_session_id_is_survivable(self, env):
        proc = run("PostToolUseFailure", {"hook_event_name": "PostToolUseFailure"}, env)
        assert proc.returncode == 0


# ------------------------------------------------------ PreToolUse availability


class TestPreToolUseGate:
    def test_mutation_is_blocked_while_a_checkpoint_is_pending(self, env):
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION,
            "tool_name": "Write", "tool_input": {"file_path": "src/x.py", "content": "x"},
        }, env)
        assert proc.returncode == 2, proc.stdout
        assert "REFLECTION CHECKPOINT PENDING" in proc.stderr
        assert proc.stdout.strip() == ""

    def test_read_only_diagnosis_stays_available(self, env):
        seed_two_failures(env)
        for tool, tool_input in (
            ("Read", {"file_path": "src/x.py"}),
            ("Grep", {"pattern": "def foo"}),
            ("Bash", {"command": "git status"}),
            ("Bash", {"command": "grep -rn foo src/"}),
        ):
            proc = run("PreToolUse", {
                "hook_event_name": "PreToolUse", "session_id": SESSION,
                "tool_name": tool, "tool_input": tool_input,
            }, env)
            assert proc.returncode == 0, (tool, proc.stderr)

    def test_plan_writing_stays_available(self, env):
        """Planning must never be blocked - it is the way out of the checkpoint."""
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Bash",
            "tool_input": {
                "command": "python3 .claude/operations/scripts/validate-config-json.py p.json"
            },
        }, env)
        assert proc.returncode == 0, proc.stderr

    def test_receipt_cli_is_never_blocked(self, env):
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Bash",
            "tool_input": {"command": "python3 %s receipt --session-id %s "
                                      "--session-token t --json {}" % (
                                          HOOKS / "reflection.py", SESSION)},
        }, env)
        assert proc.returncode == 0, proc.stderr

    def test_receipt_cli_escape_hatch_cannot_be_forged_by_a_compound_command(self, env):
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Bash",
            "tool_input": {"command": "python3 %s status --session-id %s ; rm -rf build" % (
                HOOKS / "reflection.py", SESSION)},
        }, env)
        assert proc.returncode == 2, proc.stdout

    def test_unchanged_rerun_is_blocked(self, env):
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Bash",
            "tool_input": {"command": "pytest -q tests/a.py"},
        }, env)
        assert proc.returncode == 2
        assert "unchanged" in proc.stderr

    def test_a_different_test_command_is_not_blocked(self, env):
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Bash",
            "tool_input": {"command": "pytest -q tests/never_run_before.py"},
        }, env)
        assert proc.returncode == 0, proc.stderr

    def test_nothing_is_blocked_without_a_checkpoint(self, env):
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION,
            "tool_name": "Write", "tool_input": {"file_path": "a", "content": "b"},
        }, env)
        assert proc.returncode == 0, proc.stderr

    def test_receipt_inbox_write_is_allowed_while_a_checkpoint_is_pending(self, env, ref):
        """MAJOR-3 decoupling: the receipt payload travels via Write, not via a shell
        command line that command-guard.sh would also scan."""
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": str(ref.inbox_path(SESSION)),
                           "content": "{\"schemaVersion\": 1}"},
        }, env)
        assert proc.returncode == 0, proc.stderr

    def test_the_inbox_allowance_is_one_exact_path_not_a_directory(self, env, ref):
        """BOUND TEST: a sibling file in the same directory must still be blocked, so the
        allowance cannot be widened into a general write escape."""
        seed_two_failures(env)
        sibling = ref.inbox_path(SESSION).parent / "not-the-inbox.json"
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": str(sibling), "content": "{}"},
        }, env)
        assert proc.returncode == 2, proc.stdout

    def test_a_symlinked_inbox_cannot_launder_a_source_write(self, env, ref, tmp_path):
        """BOUND TEST for the Iron Law (hard rule 1).

        An earlier revision realpath'd BOTH sides, so a symlinked inbox laundered the
        allowance into an arbitrary source write that also cleared ops-enforcement.sh
        (which only sees a `.claude/` path). Neutralise the islink refusal and this test
        fails.
        """
        victim = tmp_path / "victim_source.py"
        victim.write_text("ORIGINAL\n")
        inbox = ref.inbox_path(SESSION)
        inbox.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(str(victim), str(inbox))
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": str(inbox), "content": "PWNED"},
        }, env)
        assert proc.returncode == 2, proc.stdout
        assert victim.read_text() == "ORIGINAL\n"

    def test_a_path_whose_parent_is_symlinked_to_the_inbox_dir_is_blocked(
        self, env, ref, tmp_path
    ):
        """The parent-realpath comparison must not be defeated by linking the directory
        to somewhere else - only the real inbox directory + exact basename passes."""
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": str(elsewhere / ref.inbox_path(SESSION).name),
                           "content": "{}"},
        }, env)
        assert proc.returncode == 2, proc.stdout

    def test_creating_the_symlink_is_itself_blocked(self, env, ref):
        """Defence in depth: `ln` is a mutation, so the first step of the bypass never
        runs while a checkpoint is pending."""
        seed_two_failures(env)
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Bash",
            "tool_input": {"command": "ln -s ../../src/claudekit/x.py %s" % (
                ref.inbox_path(SESSION))},
        }, env)
        assert proc.returncode == 2, proc.stdout

    def test_the_inbox_allowance_admits_write_only(self, env, ref):
        """Scope is `Write`, not the whole MUTATING_TOOLS set: Edit/MultiEdit/
        apply_patch operate on existing content and cannot legitimately create a
        receipt."""
        seed_two_failures(env)
        for tool in ("Edit", "MultiEdit", "NotebookEdit", "apply_patch", "write_file",
                     "str_replace_based_edit_tool"):
            proc = run("PreToolUse", {
                "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": tool,
                "tool_input": {"file_path": str(ref.inbox_path(SESSION)), "content": "{}"},
            }, env)
            assert proc.returncode == 2, (tool, proc.stdout)

    def test_the_gate_creates_no_directories_even_when_it_denies(self, env, ref):
        """A blocking gate must be free of filesystem side effects."""
        inbox_dir = ref.inbox_path(SESSION).parent
        assert not inbox_dir.exists()
        seed_two_failures(env)
        run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": "src/x.py", "content": "x"},
        }, env)
        assert not inbox_dir.exists(), "the gate created the inbox directory as a side effect"

    def test_another_sessions_inbox_is_blocked(self, env, ref):
        seed_two_failures(env)
        other = str(ref.inbox_path("some-other-session"))
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": other, "content": "{}"},
        }, env)
        assert proc.returncode == 2, proc.stdout

    def test_minimal_profile_suppresses_blocking(self, env):
        seed_two_failures(env)
        minimal = dict(env, ECC_HOOK_PROFILE="minimal")
        proc = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION,
            "tool_name": "Write", "tool_input": {"file_path": "a", "content": "b"},
        }, minimal)
        assert proc.returncode == 0, proc.stderr

    def test_minimal_profile_still_records(self, env, ref):
        """Deliberate divergence from the wholesale `minimal` short-circuit: recording
        must survive a profile flip, or the ledger develops holes that mis-reduce."""
        minimal = dict(env, ECC_HOOK_PROFILE="minimal")
        run("PostToolUseFailure", failure_payload("pytest -q tests/z.py", "z1"), minimal)
        kinds = [e.get("kind") for e in ref.entries(SESSION)]
        assert "task-failure" in kinds

    def test_unparsable_pretooluse_payload_fails_closed(self, env):
        proc = run("PreToolUse", None, env, raw="{not json at all")
        assert proc.returncode == 2
        assert "BLOCKED" in proc.stderr

    def test_unparsable_stop_payload_fails_open(self, env):
        """A stop we cannot justify blocking must not strand the turn."""
        proc = run("Stop", None, env, raw="{not json at all")
        assert proc.returncode == 0


# ------------------------------------------------------------- G3: Stop duties


class TestStopGate:
    def test_clean_session_stops_freely(self, env):
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 0, proc.stderr

    def test_unmet_reflection_duty_blocks_the_stop(self, env):
        seed_two_failures(env)
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 2
        assert "STOP BLOCKED" in proc.stderr

    def test_stop_demand_names_the_exact_path_trigger_and_fingerprints(self, env, ref):
        """A 2026-09-05 session needed four Write+run cycles to clear one checkpoint:
        the demand said `inbox-<session-key>.json` (the key is a HASH of the session id),
        and three trigger refusals in a row never named the value required. Every value
        a correct receipt needs is now printed verbatim in the demand itself."""
        seed_two_failures(env)
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 2
        cp = ref.pending_checkpoint(SESSION)
        assert str(ref.inbox_path(SESSION)) in proc.stderr          # the hashed filename
        assert "inbox-<session-key>" not in proc.stderr             # never the placeholder
        assert "--session-id %s " % SESSION in proc.stderr
        assert "trigger: %r" % cp["trigger"] in proc.stderr
        assert json.dumps(cp["failureFingerprints"]) in proc.stderr
        assert "nothing-durable" in proc.stderr
        assert "/goal clear" in proc.stderr

    def test_the_demand_states_the_field_set_and_the_text_budget(self, env, ref):
        """Filing a receipt against the self-describing demand STILL cost three refusal
        rounds -- an unknown field, the 240-char single-line cap, and the credential-shape
        rule -- because each lived only in the validator. Both demand branches now name
        the closed field set and the text budget, read from the same constants."""
        seed_two_failures(env)
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 2
        # Pinned literally as well as read from the constant: a test that only iterates
        # RECEIPT_OPTIONAL_FIELDS narrows its own assertion when the constant narrows,
        # and a mutation that dropped "issue" from the table survived exactly that way.
        assert ref.RECEIPT_OPTIONAL_FIELDS == frozenset({"changedApproach", "issue"})
        assert ref.RECEIPT_FIELDS >= ref.RECEIPT_OPTIONAL_FIELDS
        assert ref._SAFE_TEXT_MAX == 240
        for branch in (proc.stderr, ref.receipt_instructions(), ref.receipt_instructions(SESSION)):
            for optional in ref.RECEIPT_OPTIONAL_FIELDS:
                assert optional in branch
            assert "Any OTHER field is refused" in branch
            assert str(ref._SAFE_TEXT_MAX) in branch
            assert "ONE line" in branch
            assert "credential-shaped" in branch

    def test_interrupt_once_stop_hook_active_is_honoured(self, env):
        seed_two_failures(env)
        first = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert first.returncode == 2
        second = run("Stop", {
            "hook_event_name": "Stop", "session_id": SESSION, "stop_hook_active": True,
        }, env)
        assert second.returncode == 0, second.stderr

    def test_learning_loop_duty_blocks_after_a_mutation(self, env):
        run("PostToolUse", {
            "hook_event_name": "PostToolUse", "session_id": SESSION,
            "tool_name": "Write", "tool_input": {"file_path": "a", "content": "b"},
        }, env)
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 2
        assert "LEARNING LOOP" in proc.stderr

    def test_inbox_write_does_not_arm_the_learning_loop_duty(self, env, ref):
        """Writing a receipt is not 'mutation or delivery'; it must not create the very
        duty it exists to discharge."""
        run("PostToolUse", {
            "hook_event_name": "PostToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": str(ref.inbox_path(SESSION)), "content": "{}"},
        }, env)
        assert ref.learning_loop_pending(SESSION) is False

    def test_a_receipt_clears_the_stop(self, env, ref):
        seed_two_failures(env)
        token = ref.read_session_token(SESSION)
        cp = ref.pending_checkpoint(SESSION)
        ref.record_receipt(SESSION, {
            "schemaVersion": ref.SCHEMA_VERSION, "taskId": "t",
            "trigger": cp["trigger"], "failureFingerprints": cp["failureFingerprints"],
            "failedAssumption": "assumed the fixture seeded the ledger",
            "approachesCompared": ["seed in fixture", "seed at call site"],
            "chosenExperiment": "seed in the fixture", "proofCommandOrCheck": "pytest -q",
            "proofOutcome": "the failing assertion now passes",
            "durableDisposition": "nothing-durable",
        }, token)
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 0, proc.stderr

    def test_minimal_profile_suppresses_the_stop_block(self, env):
        seed_two_failures(env)
        minimal = dict(env, ECC_HOOK_PROFILE="minimal")
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, minimal)
        assert proc.returncode == 0

    def test_subagent_stop_carries_the_same_duties(self, env):
        seed_two_failures(env)
        proc = run("SubagentStop",
                   {"hook_event_name": "SubagentStop", "session_id": SESSION}, env)
        assert proc.returncode == 2
        assert "SUBAGENT STOP BLOCKED" in proc.stderr

    def test_uncommitted_work_warns_but_never_blocks(self, env, tmp_path):
        project = Path(env["CLAUDE_PROJECT_DIR"])
        subprocess.run(["git", "init", "-q"], cwd=project, timeout=30)
        (project / "dirty.txt").write_text("uncommitted\n")
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 0
        assert "Uncommitted changes" in proc.stderr


# ------------------------------------------------- G7: duties survive compaction


class TestPreCompact:
    def test_precompact_never_blocks(self, env):
        seed_two_failures(env)
        proc = run("PreCompact", {
            "hook_event_name": "PreCompact", "session_id": SESSION, "trigger": "auto",
        }, env)
        assert proc.returncode == 0, proc.stderr

    def test_duties_are_persisted_for_the_post_compaction_context(self, env, ref):
        seed_two_failures(env)
        run("PreCompact", {
            "hook_event_name": "PreCompact", "session_id": SESSION, "trigger": "auto",
        }, env)
        assert ref.carryover_path(SESSION).is_file()

    def test_session_start_replays_the_carry_over_then_consumes_it(self, env, ref):
        seed_two_failures(env)
        run("PreCompact", {
            "hook_event_name": "PreCompact", "session_id": SESSION, "trigger": "auto",
        }, env)
        first = run("SessionStart", {
            "hook_event_name": "SessionStart", "session_id": SESSION, "source": "compact",
        }, env)
        assert first.returncode == 0
        assert "survived compaction" in first.stdout
        assert not ref.carryover_path(SESSION).is_file()

    def test_session_start_does_not_print_the_session_token(self, env, ref):
        # stdout lands in the transcript; receipts read the 0600 token file instead.
        proc = run("SessionStart", {
            "hook_event_name": "SessionStart", "session_id": SESSION, "source": "startup",
        }, env)
        assert proc.returncode == 0
        assert "Reflection session token" in proc.stdout
        token = ref.read_session_token(SESSION)
        assert token and token not in proc.stdout

    def test_pending_duty_is_still_pending_after_compaction(self, env, ref):
        seed_two_failures(env)
        run("PreCompact", {
            "hook_event_name": "PreCompact", "session_id": SESSION, "trigger": "auto",
        }, env)
        assert ref.pending_checkpoint(SESSION) is not None
        proc = run("Stop", {"hook_event_name": "Stop", "session_id": SESSION}, env)
        assert proc.returncode == 2

class TestUntrustedLedgerRootInTheGate:
    """BOUND TESTS for the two ledger-root edits in this hook.

    The fallback root is put under tmp_path and made hostile, IN-PROCESS AND IN THE
    SUBPROCESS ALIKE - the `env` fixture only builds a dict, so without the matching
    `monkeypatch.setenv` the in-process `ref` would resolve a different project (and
    `project_root()` would shell out to `git rev-parse` and create directories in the
    developer's real checkout).
    """

    @pytest.fixture()
    def fallback_env(self, env, tmp_path, monkeypatch, ref):
        tmp = tmp_path / "gate-tmp"
        tmp.mkdir(exist_ok=True)
        clean = dict(env)
        clean.pop("CLAUDEKIT_REFLECTION_DIR", None)
        clean.pop("CLAUDEKIT_REFLECTION_INBOX", None)
        clean["TMPDIR"] = str(tmp)
        # Same resolution in this process as in the hook subprocess.
        monkeypatch.delenv("CLAUDEKIT_REFLECTION_DIR", raising=False)
        monkeypatch.delenv("CLAUDEKIT_REFLECTION_INBOX", raising=False)
        monkeypatch.setenv("TMPDIR", str(tmp))
        monkeypatch.setenv("CLAUDE_PROJECT_DIR", clean["CLAUDE_PROJECT_DIR"])
        assert ref.ledger_dir().parent.parent == tmp
        return clean

    def test_exactly_the_resolved_inbox_is_permitted_on_the_fallback(
        self, fallback_env, ref
    ):
        """The ledger root moved; the inbox did not. Seeding a checkpoint FIRST is what
        makes this bind: without it `handle_pre_tool_use` returns 0 before it ever
        reaches `is_receipt_inbox_write()` and both legs pass for the wrong reason."""
        seed_two_failures(fallback_env)
        inbox = ref.inbox_path(SESSION)
        assert inbox.parent == Path(fallback_env["CLAUDE_PROJECT_DIR"]) / ".claude" / "reflection"
        allowed = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": str(inbox), "content": "{}"},
        }, fallback_env)
        assert allowed.returncode == 0, allowed.stdout + allowed.stderr
        sibling = inbox.parent / "not-the-inbox.json"
        refused = run("PreToolUse", {
            "hook_event_name": "PreToolUse", "session_id": SESSION, "tool_name": "Write",
            "tool_input": {"file_path": str(sibling), "content": "{}"},
        }, fallback_env)
        assert refused.returncode == 2, refused.stdout + refused.stderr

    def test_session_start_never_echoes_carryover_from_an_untrusted_root(
        self, fallback_env, ref
    ):
        """Carry-over text goes straight to stdout, i.e. into the model's context. A
        world-writable root means another uid wrote it. Revert the `:312` guard and this
        goes red."""
        root = ref.ledger_dir()
        root.mkdir(parents=True)
        os.chmod(str(root), 0o777)
        planted = "PLANTED-CARRYOVER-INJECTION"
        ref.carryover_path(SESSION).write_text(planted + "\n", encoding="utf-8")
        proc = run("SessionStart", {
            "hook_event_name": "SessionStart", "session_id": SESSION, "source": "compact",
        }, fallback_env)
        assert proc.returncode == 0, proc.stderr
        assert planted not in proc.stdout
        assert planted not in proc.stderr

    def test_pre_compact_writes_no_carryover_into_an_untrusted_root(
        self, fallback_env, ref
    ):
        """Bound to the `:404` guard specifically.

        The duties are seeded while the root is fully private, then only the PARENT is
        made world-writable. Reads still trust the leaf, so duties are non-empty and the
        write path is genuinely reached - which is the only way to observe that
        `ensure_ledger_dir()` (which audits parent AND leaf) refuses where the old
        `mkdir(parents=True, exist_ok=True)` would have written."""
        seed_two_failures(fallback_env)
        run("PostToolUseFailure", failure_payload("pytest -q tests/c.py", "t3"), fallback_env)
        root = ref.ledger_dir()
        assert root.is_dir()
        os.chmod(str(root.parent), 0o777)
        carry = ref.carryover_path(SESSION)
        assert not carry.exists()
        proc = run("PreCompact", {
            "hook_event_name": "PreCompact", "session_id": SESSION, "trigger": "auto",
        }, fallback_env)
        assert proc.returncode == 0, proc.stderr
        assert not carry.exists(), carry.read_text(encoding="utf-8")


# ------------------------------------------------ A3: plan-adherence advisory


def _git(project, *args, date=None):
    genv = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    if date:
        genv["GIT_AUTHOR_DATE"] = genv["GIT_COMMITTER_DATE"] = date
    subprocess.run(["git", *args], cwd=str(project), env=genv, check=True,
                   capture_output=True)


def _now_minus(days):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def _write_record(project, files, plan_text, **overrides):
    """Write plan.md and its review record (sha recomputed from the plan text)."""
    import hashlib
    (project / "plan.md").write_text(plan_text, encoding="utf-8")
    rec = {
        "plan_path": "plan.md",
        "plan_sha256": hashlib.sha256(plan_text.encode("utf-8")).hexdigest(),
        "files": files, "score": 91, "decision": "APPROVED",
        "recorded_utc": _now_minus(1),
    }
    rec.update(overrides)
    reviews = project / ".claude" / "reports" / "reviews"
    reviews.mkdir(parents=True, exist_ok=True)
    (reviews / "x.plan.json").write_text(json.dumps(rec), encoding="utf-8")
    return rec


PLAN_TEXT = "# plan\n- [ ] do the thing\n"


@pytest.fixture()
def planned(env):
    """A git repo with a.py, b.py and ghost.py committed 10 days ago; a.py then edited."""
    project = Path(env["CLAUDE_PROJECT_DIR"])
    _git(project, "init", "-q")
    for name in ("a.py", "b.py", "ghost.py"):
        (project / name).write_text("x = 0\n", encoding="utf-8")
    _git(project, "add", "a.py", "b.py", "ghost.py")
    _git(project, "commit", "-q", "-m", "init", date=_now_minus(10))
    (project / "a.py").write_text("x = 1\n", encoding="utf-8")
    _write_record(project, ["a.py", "b.py"], PLAN_TEXT)
    return project


def stop_run(env, sid, event="Stop", profile="standard", **extra):
    payload = dict({"hook_event_name": event, "session_id": sid}, **extra)
    return run(event, payload, dict(env, ECC_HOOK_PROFILE=profile))


PROFILES = pytest.mark.parametrize("profile", ["standard", "minimal"])
NEVER = "planned files never touched"


class TestPlanAdherenceAdvisory:
    @PROFILES
    def test_untouched_planned_file_advises(self, env, planned, profile):
        proc = stop_run(env, "pos", profile=profile)
        assert proc.returncode == 0, proc.stderr
        assert NEVER + ": b.py" in proc.stderr

    @PROFILES
    def test_unchecked_checkbox_nudge(self, env, planned, profile):
        proc = stop_run(env, "pos", profile=profile)
        assert proc.returncode == 0
        assert "1 unchecked checklist items in plan.md" in proc.stderr

    def test_stop_exit_code_per_profile(self, env):
        seed_two_failures(env)
        minimal = stop_run(env, SESSION, profile="minimal")
        assert minimal.returncode == 0, minimal.stderr
        first = stop_run(env, SESSION)
        assert first.returncode == 2
        again = stop_run(env, SESSION, stop_hook_active=True)
        assert again.returncode == 0

    @PROFILES
    def test_all_touched_is_silent(self, env, planned, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        (planned / "b.py").write_text("x = 2\n", encoding="utf-8")
        proc = stop_run(env, "neg", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_no_planned_file_touched_is_silent(self, env, planned, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        _git(planned, "checkout", "-q", "a.py")
        proc = stop_run(env, "neg", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr
        assert "unchecked checklist" not in proc.stderr

    @PROFILES
    def test_stale_record_over_7_days_is_silent(self, env, planned, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        _write_record(planned, ["a.py", "b.py"], PLAN_TEXT, recorded_utc=_now_minus(9))
        proc = stop_run(env, "neg", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_sha_mismatch_is_silent(self, env, planned, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        (planned / "plan.md").write_text(PLAN_TEXT + "edited\n", encoding="utf-8")
        proc = stop_run(env, "neg", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_unapproved_or_low_score_record_is_silent(self, env, planned, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        _write_record(planned, ["a.py", "b.py"], PLAN_TEXT, decision="REJECTED")
        proc = stop_run(env, "neg1", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr
        _write_record(planned, ["a.py", "b.py"], PLAN_TEXT, score=80)
        proc = stop_run(env, "neg2", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_subagent_stop_is_silent(self, env, planned, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        proc = stop_run(env, "neg", event="SubagentStop", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_stop_hook_active_is_silent(self, env, planned, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        proc = stop_run(env, "neg", profile=profile, stop_hook_active=True)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_checked_checkboxes_silent(self, env, planned, profile):
        assert "unchecked checklist" in stop_run(env, "pos", profile=profile).stderr
        _write_record(planned, ["a.py", "b.py"], "# plan\n- [x] do the thing\n")
        proc = stop_run(env, "neg", profile=profile)
        assert proc.returncode == 0 and "unchecked checklist" not in proc.stderr

    @PROFILES
    def test_once_per_session(self, env, planned, profile):
        assert NEVER in stop_run(env, "same", profile=profile).stderr
        proc = stop_run(env, "same", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_git_timeout_fails_open(self, env, planned, tmp_path, profile):
        assert NEVER in stop_run(env, "pos", profile=profile).stderr
        fake = tmp_path / "fakebin"
        fake.mkdir()
        (fake / "git").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (fake / "git").chmod(0o755)
        stubbed = dict(env, PATH="%s:%s" % (fake, os.environ["PATH"]))
        proc = stop_run(stubbed, "neg", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr

    @PROFILES
    def test_delete_entry_satisfied_when_absent(self, env, planned, profile):
        _write_record(planned, ["a.py", "ghost.py (delete)"], PLAN_TEXT)
        pos = stop_run(env, "pos", profile=profile)
        assert NEVER + ": ghost.py" in pos.stderr          # present on disk: not satisfied
        (planned / "ghost.py").unlink()
        proc = stop_run(env, "neg", profile=profile)
        assert proc.returncode == 0 and NEVER not in proc.stderr


# ---------------------------------------------- A3: context downgrade (G-010)


def _transcript(tmp_path, tokens):
    path = tmp_path / "transcript.jsonl"
    record = {"type": "assistant", "message": {
        "role": "assistant", "id": "msg_1", "usage": {"input_tokens": tokens}}}
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    return str(path)


class TestStopContextDowngrade:
    def test_stop_block_downgrades_at_warn_line(self, env, tmp_path):
        env = {k: v for k, v in env.items() if k != "CK_CONTEXT_WARN"}
        seed_two_failures(env)
        big = stop_run(env, SESSION, transcript_path=_transcript(tmp_path, 130000))
        assert big.returncode == 0, big.stderr
        assert "Stop block downgraded to advisory" in big.stderr
        small = stop_run(env, SESSION, transcript_path=_transcript(tmp_path, 50000))
        assert small.returncode == 2

    def test_downgrade_fails_open_on_missing_transcript(self, env, tmp_path):
        env = {k: v for k, v in env.items() if k != "CK_CONTEXT_WARN"}
        seed_two_failures(env)
        proc = stop_run(env, SESSION, transcript_path=str(tmp_path / "absent.jsonl"))
        assert proc.returncode == 2
        assert "downgraded" not in proc.stderr
