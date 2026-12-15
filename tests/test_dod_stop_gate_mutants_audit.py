"""Mutation gaps A-D2, A-D3, A-D11: each pinned constant is killed by a mutant verdict."""
import pytest
from _dod_stop_fixtures import bash, edit, mutant_hook, result, run_hook, use, write_transcript

MUTANTS = {
    "D2": ('AGENT_TOOLS = ("Agent", "Task")', 'AGENT_TOOLS = ("Agent",)',
           [edit(), use("a1", "Task", subagent_type="verifier"), result("a1")]),
    "D3": ('VERIFIER_AGENTS = ("verifier", "reviewer", "code-reviewer")',
           'VERIFIER_AGENTS = ("verifier", "reviewer")',
           [edit(), use("a1", "Agent", subagent_type="code-reviewer"), result("a1")]),
    "D11": ("|tsc|eslint)", "|tsc)",
            [edit(), bash("eslint .", "b1"), result("b1")]),
}


@pytest.mark.parametrize("ident", sorted(MUTANTS))
def test_mutant_is_killed(tmp_path, ident):
    old, new, lines = MUTANTS[ident]
    path = write_transcript(tmp_path, lines)
    payload = {"transcript_path": path}
    assert run_hook(payload, profile="standard")[0] == 0
    mutant = mutant_hook(tmp_path / "m", old, new)
    assert run_hook(payload, profile="standard", hook_path=mutant)[0] == 2
