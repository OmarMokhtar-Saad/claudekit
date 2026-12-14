"""Unit tests for claudekit.security.entropy (advisory secret scan)."""
import base64
import dataclasses
import math
import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from claudekit.security import entropy  # noqa: E402
from claudekit.security.entropy import (  # noqa: E402
    Finding,
    format_finding,
    load_allow_paths,
    scan_diff,
    scan_text,
    shannon_entropy,
)

_AL = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_RNG = random.Random(1234)
VALUE = "A1" + "".join(_RNG.choice(_AL) for _ in range(38))
LOW = "aabbccddeeffgghhii1j"
HIGH = "aabbccddeeffgg1h2i3j"


def _line(name, value, sep=" = "):
    return name + sep + value


def _diff(path, *added, start=1):
    body = "".join("+" + a + "\n" for a in added)
    return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
            f"@@ -0,0 +{start},{len(added)} @@\n{body}")


def test_planted_secret_flagged():
    q = chr(34)
    out = scan_text(_line("api_key", q + VALUE + q), "x.py")
    assert len(out) == 1
    assert "api_key" in out[0].name and out[0].bits >= 3.5 and out[0].length == 40


@pytest.mark.parametrize("name,sep", [("SECRET_TOKEN", "="), ("client_secret", ": ")])
def test_unquoted_forms_flagged(name, sep):
    assert len(scan_text(_line(name, VALUE, sep), "a.yaml")) == 1


def test_mutation_entropy_is_load_bearing(monkeypatch):
    line = _line("api_key", VALUE)
    assert len(scan_text(line, "x")) == 1
    assert scan_text(line, "x", min_bits=99.0) == []
    monkeypatch.setattr(entropy, "shannon_entropy", lambda v: 0.0)
    assert scan_text(line, "x") == []


def test_boundary_fixtures():
    assert 3.4 <= shannon_entropy(LOW) < 3.5
    assert shannon_entropy(HIGH) >= 3.6
    assert scan_text(_line("api_key", LOW), "x") == []
    assert len(scan_text(_line("api_key", HIGH), "x")) == 1


def test_never_prints_value():
    f = scan_text(_line("api_key", VALUE), "x")[0]
    assert VALUE not in format_finding(f) and VALUE not in repr(f)
    assert {x.name for x in dataclasses.fields(Finding)} == {
        "path", "line", "name", "bits", "length"}


FIXTURE = base64.b64encode(b"this is a test fixture value 123").decode()
PLANTED = base64.b64encode(random.Random(5).randbytes(30)).decode()
_UUID = "123e4567-e89b-42d3-a456-426614174000"
FP_CASES = {
    "uuid": ("session_token", _UUID),
    "md5": ("api_token", "d41d8cd98f00b204e9800998ecf8427e"),
    "sha1": ("checksum_token", "da39a3ee5e6b4b0d3255bfef95601890afd80709"),
    "sha256": ("api_token", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
    "git-oid": ("secret_ref", "4b825dc642cb6eb9a060e54bf8d69288fbee4904"),
    "b64-fixture": ("token", FIXTURE),
    "blob": ("token", "A1" + "Qx9" * 100),
    "path": ("secret_path", "/etc/app/secret-config-2024.json"),
    "url": ("token_url", "https://example.com/a1b2c3d4e5f6g7h8i9"),
    "changeme": ("password", "changeme-changeme-123"),
    "your": ("api_key", "your_api_key_here_0000"),
    "xxxx": ("token", "xxxxxxxxxxxxxxxxxxxx1"),
    "low-entropy": ("secret_name", "prod-prod-prod-prod-prod-v2"),
    "no-digit": ("tokenizer_class", "AutoTokenizerForSequenceClassification"),
}


@pytest.mark.parametrize("case", sorted(FP_CASES))
def test_false_positive_table(case):
    name, value = FP_CASES[case]
    assert scan_text(_line(name, value), "x") == []


def test_fixture_and_planted_base64_pair():
    assert shannon_entropy(FIXTURE) >= 3.5 and len(FIXTURE) == 44
    assert len(PLANTED) == 40
    bits = shannon_entropy(PLANTED)
    assert 3.5 <= bits < math.log2(40) + 1e-9
    out = scan_text(_line("token", PLANTED), "x")
    assert len(out) == 1 and out[0].length == 40
    assert out[0].bits == pytest.approx(bits, abs=0.05)


def test_env_reference_not_matched():
    assert scan_text(_line("api_key", chr(34) + "${API_KEY_FROM_ENV_STORE}" + chr(34)), "x") == []


def test_inline_marker():
    line = _line("api_key", VALUE)
    assert len(scan_text(line, "x")) == 1
    assert scan_text(line + "  # ck-allow-entropy", "x") == []


def test_allowlist_files(tmp_path):
    (tmp_path / ".entropy-allow").write_text("# c\nsecrets/*.yaml\n")
    (tmp_path / ".gitleaksignore").write_text("conf/app.yaml:generic:3\nbare.yaml\n")
    allow = load_allow_paths(tmp_path)
    for p in ("secrets/a.yaml", "conf/app.yaml", "bare.yaml"):
        assert scan_diff(_diff(p, _line("api_key", VALUE)), allow) == []
    assert len(scan_diff(_diff("other/a.yaml", _line("api_key", VALUE)), allow)) == 1
    assert load_allow_paths(tmp_path / "missing") == []


@pytest.mark.parametrize("p", ["package-lock.json", "logo.png"])
def test_skipped_paths(p):
    assert scan_diff(_diff(p, _line("api_key", VALUE))) == []


def test_removed_lines_ignored_and_line_numbers():
    sec = _line("api_key", VALUE)
    diff = (
        "diff --git a/f b/f\n--- a/f\n+++ b/f\n"
        f"@@ -1,1 +0,0 @@\n-{sec}\n"
        f"@@ -9,0 +10,2 @@\n+plain\n+{sec}\n"
        f"@@ -20,1 +30,1 @@\n-x\n+{sec}\n"
    )
    assert [f.line for f in scan_diff(diff)] == [11, 30]


def test_format_finding_cleans_path():
    f = Finding("a\x1b[31m\rb", 1, "token", 4.0, 40)
    out = format_finding(f)
    assert "\x1b" not in out and "\r" not in out and out.startswith("entropy-advisory: a?[31m?b:1")


@pytest.mark.parametrize("text", [
    "token=" * 20000,
    "a" * 100000,
    "secret" + "a" * 100000,
    ("api_key = " + "A1" * 5000 + "\n") * 200,
    "token " * 20000,
])
def test_performance_budget(text):
    t = time.perf_counter()
    scan_text(text, "x")
    assert time.perf_counter() - t < 2.0
