"""Behavioral tests for .claude/operations/scripts/failure-classify.py.

The script is run as a subprocess on REAL captured outputs (tests/fixtures/failure_samples.md).
The highest-value guard is that no product output is ever labelled non_product.

Mutation proof (executed once by the implementer, see the P8 plan Step 3.5):
  A. delete the EADDRINUSE/Address already in use rows  -> port_in_use samples go red.
  B. delete the AssertionError and `E   assert` product rows -> the product-never-non_product
     test and the adversarial "Permission denied inside an AssertionError" sample go red.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".claude" / "operations" / "scripts" / "failure-classify.py"
SAMPLES = REPO / "tests" / "fixtures" / "failure_samples.md"
HEADER = re.compile(r"^=== (\S+) \| expect=(\w+)/(\w+) \| status=(\S+) \| source=(\w+) ===$")


def parse_samples():
    out, cur = {}, None
    for line in SAMPLES.read_text().splitlines():
        m = HEADER.match(line)
        if m:
            cur = {"cls": m[2], "cat": m[3], "status": m[4], "source": m[5], "lines": []}
            out[m[1]] = cur
        elif line.startswith("=== ") and "| expect=" in line:
            raise AssertionError("malformed sample header: " + line)
        elif cur is not None:
            cur["lines"].append(line)
    for s in out.values():
        s["text"] = "\n".join(s["lines"]).strip("\n") + "\n"
    return out


SAMPLE_MAP = parse_samples()


def run_classify(text, *args, raw=False):
    env = {**os.environ, "ECC_HOOK_PROFILE": "standard"}
    data = text if isinstance(text, bytes) else text.encode()
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=data,
                          capture_output=True, env=env, timeout=10)


def verdict(proc):
    return json.loads(proc.stdout.decode())


def classify_sample(name):
    s = SAMPLE_MAP[name]
    args = [] if s["status"] == "-" else ["--status", s["status"]]
    return verdict(run_classify(s["text"], *args))


def test_samples_meet_the_plan_minimum():
    assert len(SAMPLE_MAP) >= 20
    assert {s["source"] for s in SAMPLE_MAP.values()} <= {"captured", "verbatim"}


@pytest.mark.parametrize("name", sorted(SAMPLE_MAP))
def test_sample_class_and_category(name):
    got = classify_sample(name)
    assert (got["class"], got["category"]) == (SAMPLE_MAP[name]["cls"], SAMPLE_MAP[name]["cat"])


def test_no_product_sample_is_ever_non_product():
    names = [n for n, s in SAMPLE_MAP.items() if s["cls"] == "product"]
    assert len(names) >= 9  # 7 product + 2 adversarial
    for name in names:
        got = classify_sample(name)
        assert got["class"] == "product", name
        assert got["action"] == "fix", name


def test_adversarial_permission_denied_in_assertion_is_product():
    assert classify_sample("adversarial-permission-in-assert")["class"] == "product"


def test_mixed_sample_lists_network_as_also_non_product():
    got = classify_sample("adversarial-econnrefused-plus-assert")
    assert got["class"] == "product" and got["also_non_product"] == ["network"]
    assert classify_sample("product-mixed-network-log")["also_non_product"] == ["network"]


def test_status_hints_only_without_text():
    assert verdict(run_classify("", "--status", "127"))["category"] == "missing_binary"
    assert verdict(run_classify("", "--status", "126"))["category"] == "permission"
    assert verdict(run_classify("", "--status", "1"))["class"] == "unknown"
    got = verdict(run_classify("", "--status", "124"))
    assert (got["category"], got["action"], got["confidence"]) == ("timeout", "rerun-once", "low")
    assert verdict(run_classify("", "--status", "137"))["category"] == "resource"
    text_wins = verdict(run_classify("AssertionError: x", "--status", "127"))
    assert text_wins["class"] == "product"


def test_exit_code_flag_only_for_non_product():
    assert run_classify(SAMPLE_MAP["missing-binary-bash"]["text"], "--exit-code").returncode == 3
    assert run_classify(SAMPLE_MAP["product-tsc"]["text"], "--exit-code").returncode == 0
    assert run_classify(SAMPLE_MAP["unknown-make-error"]["text"], "--exit-code").returncode == 0
    assert run_classify(SAMPLE_MAP["missing-binary-bash"]["text"]).returncode == 0


def test_fail_soft_on_empty_and_garbage():
    assert verdict(run_classify(""))["class"] == "unknown"
    junk = run_classify(os.urandom(1024 * 1024))
    assert junk.returncode == 0 and verdict(junk)["class"] in {"unknown", "product", "non_product"}
    assert run_classify(b"\xff\xfe\x00 garbage").returncode == 0
    missing = run_classify("", "--file", "/nonexistent/failure-output.txt")
    assert missing.returncode == 2


def test_file_flag_reads_a_file(tmp_path):
    f = tmp_path / "out.txt"
    f.write_text(SAMPLE_MAP["port-in-use-node"]["text"])
    got = verdict(run_classify("", "--file", str(f)))
    assert got["category"] == "port_in_use"


def test_action_mapping():
    assert classify_sample("timeout-sleep")["action"] == "rerun-once"
    assert classify_sample("flake-rerun")["action"] == "rerun-once"
    assert classify_sample("missing-binary-bash")["action"] == "escalate"
    assert classify_sample("network-npm-enotfound")["action"] == "escalate"
    assert classify_sample("product-rustc")["action"] == "fix"
    assert classify_sample("unknown-cannot-find-module")["action"] == "diagnose"


def test_evidence_is_bounded():
    got = verdict(run_classify("AssertionError " + "x" * 5000 + "\n"))
    assert all(len(e) <= 160 for e in got["evidence"])


def _cv(text):
    return verdict(run_classify(text))


@pytest.mark.parametrize("text", [
    "ValueError: bad\nWARNING: Permission denied reading cache",
    "org.opentest4j.AssertionFailedError: expected 1\nCaused by: java.net.ConnectException: "
    "Connection refused",
    "panic: runtime error: index out of range [3] with length 3\nread tcp: ECONNRESET",
    "FAILED tests/test_x.py::test_flaky_cache\nE   KeyError: 'a'",
    "    calc_test.go:12: got 5, want 3\nConnection refused",
    "thread 'x' panicked at src/lib.rs:3:5:\nassertion `left == right` failed\n"
    "Connection refused",
])
def test_product_not_hidden_by_noisy_environment_line(text):
    got = _cv(text)
    assert got["class"] == "product" and got["action"] == "fix"


@pytest.mark.parametrize("text", [
    "RuntimeError: Event loop is closed\nConnection refused",
    "StopIteration\nConnection refused",
    "panic: dial tcp 127.0.0.1:5432: ECONNREFUSED",
    "thread 'x' panicked at src/lib.rs:3:5:\ncalled `Result::unwrap()` on an `Err` value: "
    "Os { code: 111, kind: ConnectionRefused }\nECONNREFUSED",
    "panic: test timed out after 10m0s",
])
def test_environment_wrappers_not_promoted_to_product(text):
    assert _cv(text)["class"] != "product"


@pytest.mark.parametrize("text", [
    "FAILED test_flaky_cache\nConnection refused",
    "FAILED tests/flaky/test_x.py::test_a\nConnection refused",
    "FAILED testFlakyCache\nConnection refused",
    "FAILED flaky.py::test_a\nConnection refused",
    "FAILED flaky.spec.ts\nConnection refused",
    "@flaky\nConnection refused",
    "@flaky(max_runs=3)\nConnection refused",
    "@pytest.mark.flaky\nConnection refused",
])
def test_flaky_name_is_not_a_flake_verdict(text):
    assert _cv(text)["category"] == "network"


@pytest.mark.parametrize("text", [
    "this test is flaky", "[flaky] test_a failed", "Flaky: yes", "known flaky.", "passed on retry",
])
def test_real_flake_markers_still_flake(text):
    assert (_cv(text)["class"], _cv(text)["category"]) == ("non_product", "flake")


def test_ansi_colored_assert_is_product():
    text = "\x1b[1m\x1b[31mE       assert 1 == 2\x1b[0m\n\x1b[31mConnection refused\x1b[0m"
    assert _cv(text)["class"] == "product"


def test_runs_from_a_copy_with_only_the_neighbour_file(tmp_path):
    for name in ("failure-classify.py", "outcome_parsers.py"):
        (tmp_path / name).write_text((SCRIPT.parent / name).read_text())
    proc = subprocess.run([sys.executable, str(tmp_path / "failure-classify.py")],
                          cwd="/", input=b"ValueError: x\n", capture_output=True, timeout=10)
    assert proc.returncode == 0 and json.loads(proc.stdout)["class"] == "product"
