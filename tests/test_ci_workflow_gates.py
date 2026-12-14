"""Text-level assertions on the CI gates: blocking security scan, PR-only cancel, ceiling step."""

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CI = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
SEC = (REPO / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")


def _job(text, name):
    m = re.search(r"^  %s:\n(.*?)(?=^  \S[^\n]*:\n|\Z)" % re.escape(name), text, re.M | re.S)
    assert m, "job %s not found" % name
    return m.group(1)


def test_ci_concurrency_cancels_only_pull_requests():
    m = re.search(r"^concurrency:\n((?:  .*\n)+)", CI, re.M)
    assert m, "no top-level concurrency block"
    block = m.group(1)
    cancel = re.search(r"cancel-in-progress:\s*(.+)", block).group(1).strip()
    assert cancel != "true" and "pull_request" in cancel
    group = re.search(r"group:\s*(.+)", block).group(1)
    assert "github.event_name" in group
    assert "github.ref" in block and "pull_request.number" in block
    assert "(github.event_name == 'push' && github.sha)" in group
    assert CI.index("concurrency:") < CI.index("\njobs:")


def test_macos_test_job_runs_on_schedule_and_dispatch_only():
    block = _job(CI, "test")
    ifs = re.findall(r"^    if: (.*)$", block, re.M)
    assert ifs == ["${{ github.event_name == 'schedule' || github.event_name == 'workflow_dispatch' }}"]
    assert re.search(r"^    name: tests \(macos-latest.*\n    if: ", block, re.M)


def test_only_ci_ok_needs_the_test_job():
    jobs = CI.split("\njobs:\n", 1)[1]
    for name in re.findall(r"^  ([\w-]+):$", jobs, re.M):
        if name == "ci-ok":
            continue
        needs = re.search(r"^    needs:(.*)$", _job(CI, name), re.M)
        assert not needs or not re.search(r"\btest\b", needs.group(1)), name


def test_ceiling_step_is_pr_only_and_requires_baseline_in_coverage_job():
    cov = _job(CI, "coverage")
    assert "fetch-depth: 0" in cov
    i = cov.index("check-ceiling-raise.py")
    step = cov[cov.rfind("- name:", 0, i):cov.index("\n", i)]
    assert "if: github.event_name == 'pull_request'" in step
    assert "--require-baseline" in step


def test_security_scan_is_blocking():
    assert "|| true" not in SEC
    assert "2>/dev/null" not in SEC


def test_security_tools_are_pinned():
    m = re.search(r"run: pip install (.+)", SEC)
    assert m, "install step missing"
    for tool in m.group(1).split():
        assert "==" in tool, "%s is not version-pinned" % tool


def test_upload_step_runs_always():
    i = SEC.index("Upload security reports")
    assert "if: always()" in SEC[i:i + 120]


def test_bandit_baseline_flag_and_file_agree():
    assert "[ -f .bandit-baseline.json ]" in SEC
    assert "-b .bandit-baseline.json" in SEC
    assert (REPO / ".bandit-baseline.json").is_file()


def test_every_registered_ceiling_path_exists():
    spec = importlib.util.spec_from_file_location(
        "check_ceiling_raise", REPO / "scripts" / "check-ceiling-raise.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for path, _extractor, _direction in mod.REGISTRY:
        assert (REPO / path).is_file(), "registered ceiling file missing: %s" % path
