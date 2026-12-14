"""Hook-level tests: entropy advisory in pre-commit.sh."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _entropy_hook_helpers import (  # noqa: E402
    hook_log,
    make_bin_without_python,
    make_hook_repo,
    plant_quoted,
    plant_yaml_secret,
    random_value,
    run_hook,
)

VALUE = random_value()


def _stub(repo, body):
    pkg = repo / "src" / "claudekit" / "security"
    pkg.mkdir(parents=True)
    (repo / "src" / "claudekit" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("")
    (pkg / "__main__.py").write_text(body)


def test_advisory_and_red_control(tmp_path):
    repo = make_hook_repo(tmp_path)
    plant_yaml_secret(repo, VALUE)
    r = run_hook(repo)
    log = hook_log(repo)
    assert r.returncode == 0
    assert "[pre-commit] entropy-advisory: app.yaml:1 name=client_secret" in r.stderr
    assert "(advisory only; add ck-allow-entropy" in r.stderr
    assert "entropy-advisory: app.yaml:1" in log
    assert "No secrets detected in staged files" in log and "Pre-commit hook passed" in log
    assert all(VALUE not in s for s in (r.stdout, r.stderr, log))
    red = make_hook_repo(tmp_path / "red")
    plant_quoted(red, random_value(12, seed=7))
    r2 = run_hook(red)
    assert r2.returncode == 1 and "SECRETS CHECK FAILED" in r2.stdout


def test_fail_open_without_python(tmp_path):
    repo = make_hook_repo(tmp_path)
    plant_yaml_secret(repo, VALUE)
    bindir = make_bin_without_python(tmp_path)
    ok = subprocess.run(["git", "--version"], env={"PATH": str(bindir)}, capture_output=True)
    assert ok.returncode == 0
    import shutil
    assert shutil.which("python3", path=str(bindir)) is None
    r = run_hook(repo, path=str(bindir))
    log = hook_log(repo)
    out = r.stdout + r.stderr
    assert r.returncode == 0 and "entropy-advisory" not in out and "Traceback" not in out
    for text in ("No secrets detected in staged files",
                 "No build_cmd configured, skipping build step", "Pre-commit hook passed"):
        assert text in log


def test_old_package_fails_open_and_stub_is_live(tmp_path):
    old = (r'import sys; sys.stderr.write("unknown subcommand: scan-entropy\n"); sys.exit(2)')
    repo = make_hook_repo(tmp_path / "old", src="none")
    _stub(repo, old)
    plant_yaml_secret(repo, VALUE)
    r = run_hook(repo)
    out = r.stdout + r.stderr
    assert r.returncode == 0
    assert not any(t in out for t in ("entropy-advisory", "unknown subcommand", "Traceback"))
    log = hook_log(repo)
    assert "Pre-commit hook passed" in log and "No secrets detected in staged files" in log
    live = make_hook_repo(tmp_path / "live", src="none")
    _stub(live, 'print("entropy-advisory: app.yaml:1 name=x bits=4.0 len=40")')
    plant_yaml_secret(live, VALUE)
    r2 = run_hook(live)
    assert r2.returncode == 0 and "[pre-commit] entropy-advisory: app.yaml:1 name=x" in r2.stderr
