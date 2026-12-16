"""ce2-hooks: dod-stop-gate stop_hook_active deny-list (A-F28) and Bash writes as edits (A-F6)."""
import time

import pytest
from _dod_stop_fixtures import bash, edit, result, run_hook, write_transcript


def _code(tmp_path, lines, extra=None):
    payload = {"transcript_path": write_transcript(tmp_path, lines)}
    payload.update(extra or {})
    return run_hook(payload, profile="standard")[0]


def _bash_only(tmp_path, command, res=None):
    lines = [bash(command)] + ([res] if res else [])
    return _code(tmp_path, lines)


@pytest.mark.parametrize("key", ["stop_hook_active", "stopHookActive"])
@pytest.mark.parametrize("value", ["false", "False", "0", 0, False, None, "", "off", "no"])
def test_false_forms_of_stop_hook_active_do_not_allow(tmp_path, key, value):
    """Old: the string "false" was truthy, so the stop was silently allowed."""
    assert _code(tmp_path, [edit()], {key: value}) == 2


@pytest.mark.parametrize("value", [True, 1, "true", "True", "yes"])
def test_true_forms_still_allow(tmp_path, value):
    assert _code(tmp_path, [edit()], {"stop_hook_active": value}) == 0


def test_bash_sed_i_on_code_file_without_tests_blocks(tmp_path):
    """Old: exit 0, the Bash edit was invisible."""
    assert _bash_only(tmp_path, "sed -i 's/a/b/' src/x.py") == 2


POSITIVE = [
    "cat > a.py <<EOF\nx = 1\nEOF",
    "echo hi >> app.py",
    "printf x | tee -a lib.go",
    "cp a.py b.py",
    "python3 -c \"open('m.py','w').write('x')\"",
    "perl -pi -e 's/a/b/' z.rb",
    "cat > h.py <<'EOF'\nprint(\"it's\")\nEOF",
    "mv x.py y.py 2>/dev/null",
    "cp a.py b.py 2>&1",
    'echo "import mypy" > a.py',
    "sed -i 's/ tsc / x /' a.ts",
    "cat > run.py <<EOF\npytest -q\nEOF",
]
NEGATIVE = [
    'echo "x > a.py"',
    "pytest -q 2>&1 | tee out.txt",
    "cat a.py > /dev/null",
    "ls > out.log",
    "echo x > .claude/plans/p.py",
    "echo x > changelog.d/x.py",
    "git status",
    'echo "unterminated > a.py',
    "cat > notes.txt <<EOF\necho x > fake.py\nEOF",
]


@pytest.mark.parametrize("command", POSITIVE)
def test_bash_code_writes_block(tmp_path, command):
    assert _bash_only(tmp_path, command) == 2


@pytest.mark.parametrize("command", NEGATIVE)
def test_bash_non_writes_do_not_block(tmp_path, command):
    assert _bash_only(tmp_path, command) == 0


def test_test_before_bash_write_does_not_clear_it(tmp_path):
    """Old: the Bash write was invisible, so the gate allowed."""
    lines = [bash("pytest", "t1"), result("t1"), bash("sed -i 's/a/b/' x.py", "b2"),
             result("b2")]
    assert _code(tmp_path, lines) == 2


def test_bash_write_then_later_pytest_passes(tmp_path):
    base = [bash("sed -i 's/a/b/' x.py", "b1"), result("b1")]
    assert _code(tmp_path, base + [bash("pytest", "t1"), result("t1")]) == 0
    failing = base + [bash("pytest", "t1"), result("t1", "boom", True)]
    assert _code(tmp_path, failing) == 2


def test_same_command_write_and_pytest_counts_receipt(tmp_path):
    lines = [bash("sed -i 's/a/b/' x.py && pytest -q"), result("b1")]
    assert _code(tmp_path, lines) == 0


def test_same_command_failed_run_still_blocks(tmp_path):
    lines = [bash("sed -i 's/a/b/' x.py && pytest -q"), result("b1", "boom", True)]
    assert _code(tmp_path, lines) == 2


def test_test_then_write_is_known_limit(tmp_path):
    """Fail-open limit: `pytest && sed -i` is credited as verified (left-to-right assumed)."""
    lines = [bash("pytest -q && sed -i 's/a/b/' x.py"), result("b1")]
    assert _code(tmp_path, lines) == 0


def test_failed_pure_bash_write_is_not_an_edit(tmp_path):
    assert _bash_only(tmp_path, "cp a.py b.py", result("b1", "Exit code 1")) == 0


def test_many_bash_calls_stay_inside_the_deadline(tmp_path):
    """The shell parse must not eat the 5 s budget (an overrun fails open to exit 0)."""
    lines = []
    for i in range(3000):
        lines.append(bash("sed -i 's/a/b/' x.py && echo done", "b%d" % i))
    lines += [bash("ls -la /tmp", "z%d" % i) for i in range(3000)]
    start = time.time()
    assert _code(tmp_path, lines) == 2
    assert time.time() - start < 4.5
