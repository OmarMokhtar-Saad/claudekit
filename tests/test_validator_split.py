"""Pins for the split of command_validator: re-exports, module size, import direction."""
import ast

import pytest
from validator_tree_helpers import VALIDATOR_DIR

from claudekit.security import command_rules, git_checks, heredoc, shell_parse
from claudekit.security import command_validator as facade

HOMES = {
    "DEFAULT_ALLOWLIST": command_rules, "BLOCKLIST": command_rules,
    "DANGEROUS_PATTERNS": command_rules, "_ENV_ASSIGN_RE": command_rules,
    "_SAFE_ENV_ASSIGN_NAMES": command_rules, "_EXEC_STEERING_ENV_NAMES": command_rules,
    "_SHELL_BUILTIN_DENY": command_rules, "_SEPARATORS": command_rules,
    "_REDIRECTS": command_rules,
    "credential_url_violation": git_checks, "_git_restore_violation": git_checks,
    "_git_restore_args": git_checks,
    "_quoted_heredoc_delimiters": heredoc, "_strip_quoted_heredoc_bodies": heredoc,
    "_split_unquoted_newlines": shell_parse, "_strip_adjacent_fds": shell_parse,
    "_expansion_stripped_base": shell_parse,
}
SIBLINGS = ["command_rules", "git_checks", "shell_parse", "heredoc", "heredoc_ask"]


@pytest.mark.parametrize("name", sorted(HOMES))
def test_a_reexport_is_the_home_modules_object(name):
    assert getattr(facade, name) is getattr(HOMES[name], name)


def test_the_validator_class_stays_importable():
    assert facade.CommandValidator.__module__ == "claudekit.security.command_validator"


@pytest.mark.parametrize("name", SIBLINGS + ["command_validator"])
def test_a_security_module_stays_within_300_lines(name):
    lines = (VALIDATOR_DIR / f"{name}.py").read_text().count("\n")
    assert lines <= 300, f"{name}.py is {lines} lines"


@pytest.mark.parametrize("name", SIBLINGS)
def test_no_sibling_imports_the_validator_back(name):
    tree = ast.parse((VALIDATOR_DIR / f"{name}.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.module != "command_validator", name
            assert "command_validator" not in {a.name for a in node.names}, name
        elif isinstance(node, ast.Import):
            assert all("command_validator" not in a.name for a in node.names), name


def test_the_segment_and_substitution_delegates_keep_their_output():
    assert facade.CommandValidator._split_segments("a && b | c") == [["a"], ["b"], ["c"]]
    assert facade.CommandValidator._command_substitutions("x $(y) `z`") == ["y", "z"]
