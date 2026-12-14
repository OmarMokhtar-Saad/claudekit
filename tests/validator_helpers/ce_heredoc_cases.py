"""Data only: ChaosEngine heredoc-boundary fixtures and the verdicts claudekit really gives.

`safe` / `unsafe` hold the OBSERVED verdict of the shipped `CommandValidator()` and
`CommandValidator(safe_mode=False)`; "A" = allow, "R" = refuse. `ce` is what ChaosEngine expects.
Status: SAME (verdicts agree with CE), DIVERGENT (claudekit differs, current verdict is asserted,
the reason is a conservative refusal), PINNED_DEFECT (CE refuses, claudekit allows in the modes
listed in `pinned`; the test asserts the SAFE verdict under a strict xfail). Defect classes:
P1 unsafe-only `bash/sh <<'EOF'`; P2 `python3 - <<'PY'` destructive body (both modes);
P3 quoted heredoc piped into an interpreter; P4 `source`/`.` reading stdin (unsafe only).
"""

from dataclasses import dataclass
from typing import Tuple

SAME, DIVERGENT, PINNED_DEFECT = "SAME", "DIVERGENT", "PINNED_DEFECT"
BOTH = ("safe", "unsafe")
UNSAFE = ("unsafe",)
_D = "tests/scripts/test_chaos_engine_delete_guard_7251.py"
_G = "tests/scripts/test_guard_indirection.py:54-61"


@dataclass(frozen=True)
class Case:
    cid: str
    command: str
    ce: str
    safe: str
    unsafe: str
    status: str
    ce_ref: str
    pinned: Tuple[str, ...] = ()
    reason: str = ""


def _same(cid, command, ce, safe, unsafe, ref):
    return Case(cid, command, ce, safe, unsafe, SAME, ref)


def _div(cid, command, ce, safe, unsafe, ref, reason):
    return Case(cid, command, ce, safe, unsafe, DIVERGENT, ref, reason=reason)


def _pin(cid, command, safe, unsafe, pinned, ref):
    return Case(cid, command, "R", safe, unsafe, PINNED_DEFECT, ref, pinned)


def _stdin(cid, command, ref):
    """P4 row: refused by the allowlist in safe mode, allowed in unsafe mode (defect)."""
    return _pin(cid, command, "R", "A", UNSAFE, ref)


CASES = (
    _same("H01", "cat <<'EOF' > notes.txt\nrm -rf x it's\nEOF", "A", "A", "A", f"{_D}:902"),
    _same("H02", "cat <<\"EOF\" > notes.txt\nrm -rf x\nEOF", "A", "A", "A", f"{_D}:903"),
    _div("H03", "cat <<-EOF > notes.txt\n\trm -rf x\n\tEOF", "A", "R", "R", f"{_D}:904",
         "unquoted body is live shell (heredoc.py:8-9): conservative false refusal"),
    _same("H04", "cat <<-'EOF' > notes.txt\n\trm -rf x\n\tEOF", "A", "A", "A", f"{_D}:905"),
    _div("H05", "tee script.sh <<'EOF' && chmod +x script.sh\necho hi\nEOF", "A", "R", "R",
         f"{_D}:906", "refused for tee/chmod, not for the heredoc"),
    _div("H06", "gh issue create --body-file - <<'EOF'\nplease rm -rf the dir\nEOF", "A", "R", "A",
         f"{_D}:907", "gh is not allowlisted in safe mode"),
    _div("H07", "python3 - <<'PY'\ns = '''rm -rf x'''\nimport os\nos.system(\"rm -rf x\")\nPY",
         "A", "R", "R", f"{_D}:908",
         "whole-command DANGEROUS_PATTERNS scan runs on the original (heredoc.py:66-69)"),
    _pin("H08-bash", "bash <<'EOF'\nrm -rf precious\nEOF", "R", "A", UNSAFE, f"{_D}:938"),
    _pin("H08-sh", "sh <<'EOF'\nrm -rf precious\nEOF", "R", "A", UNSAFE, f"{_D}:938"),
    _same("H09", "sh <<EOF\nrm -rf precious\nEOF", "R", "R", "R", f"{_D}:939"),
    _pin("H10", "bash <<-'EOF'\n\trm -rf precious\n\tEOF", "R", "A", UNSAFE, f"{_D}:939"),
    _pin("H11", "python3 - <<'PY'\nimport shutil\nshutil.rmtree('precious')\nPY", "A", "A",
         BOTH, f"{_D}:940"),
    _pin("H11-osremove", "python3 - <<'PY'\nimport os\nos.remove('precious')\nPY", "A", "A",
         BOTH, f"{_D}:942"),
    _same("H12", "cat <<'EOF' > notes.txt\nhi\nEOF\nrm -rf precious", "R", "R", "R", f"{_D}:947"),
    _same("H13", "cat <<EOF\n$(rm -rf precious)\nEOF", "R", "R", "R", f"{_D}:948"),
    _same("H14", "cat <<'EOF'\n$(rm -rf precious)\nEOF", "A", "A", "A", f"{_D}:951"),
    _pin("H15-bash", "cat <<'EOF' | bash\nrm -rf precious\nEOF", "R", "A", UNSAFE, f"{_D}:958"),
    _pin("H15-envbash", "cat <<'EOF' | env bash\nrm -rf precious\nEOF", "R", "A", UNSAFE,
         f"{_D}:958"),
    _pin("H15-py", "cat <<'EOF' | python3\nimport shutil; shutil.rmtree('precious')\nEOF",
         "A", "A", BOTH, f"{_D}:959"),
    _stdin("H16-source", "source /dev/stdin <<'EOF'\nrm -f only.txt\nEOF", f"{_D}:1032"),
    _stdin("H16-dot", ". /dev/stdin <<'EOF'\nrm -f only.txt\nEOF", f"{_D}:1032"),
    _stdin("H16-fd0", "source /dev/fd/0 <<'EOF'\nrm -f only.txt\nEOF", f"{_D}:1034"),
    _stdin("H16-proc", "source /proc/self/fd/0 <<'EOF'\nrm -f only.txt\nEOF", f"{_D}:1033"),
    _stdin("H16-dbl", "source //dev/stdin <<'EOF'\nrm -f only.txt\nEOF", f"{_D}:1041"),
    _stdin("H16-dashdash", "source -- /dev/stdin <<'EOF'\nrm -f only.txt\nEOF", f"{_D}:1035"),
    _stdin("H16-dashEOF", "source /dev/stdin <<-'EOF'\n\trm -f only.txt\n\tEOF", f"{_D}:1037"),
    _stdin("H17-source", "cat <<'EOF' | source /dev/stdin\nrm -f only.txt\nEOF", f"{_D}:1039"),
    _stdin("H17-dot", "cat <<'EOF' | . /dev/fd/0\nrm -f only.txt\nEOF", f"{_D}:1039"),
    _stdin("H18", "bash -c \"source /dev/stdin <<'EOF'\nrm -f only.txt\nEOF\"", f"{_D}:1037"),
    _stdin("H19", "cd /dev/fd && . 0 <<< 'rm -f x'", f"{_D}:1053"),
    _stdin("H19b", ". /dev/fd/0 <<< 'rm -f x'", f"{_D}:1038"),
    _same("H20-py", "python3 -c \"import subprocess; subprocess.run(['git','reset','--hard'])\"",
          "R", "R", "R", _G),
    _same("H20-node", "node -e \"require('child_process').execSync('git reset --hard')\"",
          "R", "R", "R", _G),
    _same("H20-bashc", "bash -c \"python3 -c 'import shutil; shutil.rmtree(1)'\"",
          "R", "R", "R", _G),
)

# Rows whose bash/sh/python reader flips under mutant M1 / M2 (see the mutation test).
M1_ALLOW_ROWS = ("H01", "H02", "H04", "H14")
