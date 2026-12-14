"""Behavioural tests for reviewer-model recording and the `rates` report.

Every test drives review-record.py through subprocess against a tmp tree
(plan: plan-reviewer-opus). ECC_HOOK_PROFILE is forced explicitly.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["ECC_HOOK_PROFILE"] = "minimal"

REPO = Path(__file__).resolve().parent.parent
RECORD = REPO / ".claude" / "operations" / "scripts" / "review-record.py"

BLOCK = """=== REVIEW ===
SCORE: %d
DECISION: %s
%s=== END REVIEW ===
"""
APPROVED = BLOCK % (93, "APPROVED", "")
REVISE = BLOCK % (70, "REVISE", "- [CRITICAL] a thing is wrong\n")
CANNOT = "CANNOT REVIEW: nothing to look at\n"
CODE_REVIEW_REQ = BLOCK % (75, "REVISE", "- [MAJOR] edge case\n- [MINOR] naming\n")


def run(cwd, *argv, stdin=None):
    env = dict(os.environ, ECC_HOOK_PROFILE="minimal")
    return subprocess.run([sys.executable, str(RECORD)] + [str(a) for a in argv],
                          cwd=str(cwd), input=stdin, capture_output=True, text=True,
                          timeout=120, env=env)


def make_tree(tmp_path, name="plan-demo.md"):
    plans = tmp_path / ".claude" / "plans"
    plans.mkdir(parents=True, exist_ok=True)
    (tmp_path / ".claude" / "reports" / "reviews").mkdir(parents=True, exist_ok=True)
    plan = plans / name
    plan.write_text("# Plan\n\nFiles: `app.py`\n", encoding="utf-8")
    return plan


def reviews(tmp_path):
    return tmp_path / ".claude" / "reports" / "reviews"


def load(tmp_path, slug="demo"):
    return json.loads((reviews(tmp_path) / ("%s.plan.json" % slug)).read_text("utf-8"))


def transcript(path, models):
    lines = []
    for m in models:
        lines.append(json.dumps({"message": {"role": "assistant", "model": m,
                                             "content": [{"type": "text", "text": APPROVED}]}}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class TestModelIsRecorded:
    def test_a_asserted_model_is_stored_and_survives_a_re_review(self, tmp_path):
        plan = make_tree(tmp_path)
        r = run(tmp_path, "plan-write", plan, "--from-review", "-", "--reviewer-role",
                "reviewer", "--reviewer-model", "opus", stdin=REVISE)
        assert r.returncode == 0, r.stderr
        rec = load(tmp_path)
        assert rec["reviewer_model"] == "opus" and rec["model_source"] == "asserted"
        r = run(tmp_path, "plan-write", plan, "--from-review", "-", "--reviewer-role",
                "reviewer", "--reviewer-model", "sonnet", stdin=APPROVED)
        assert r.returncode == 0, r.stderr
        rec = load(tmp_path)
        assert rec["reviewer_model"] == "sonnet"
        assert rec["rounds"][0]["reviewer_model"] == "opus"

    def test_no_flag_records_unknown(self, tmp_path):
        plan = make_tree(tmp_path)
        run(tmp_path, "plan-write", plan, "--from-review", "-", stdin=APPROVED)
        rec = load(tmp_path)
        assert rec["reviewer_model"] == "unknown" and rec["model_source"] == "unknown"

    def test_b_transcript_model_wins(self, tmp_path):
        plan = make_tree(tmp_path)
        t = transcript(tmp_path / "agent-abc.jsonl", ["claude-haiku-5", "claude-opus-5"])
        r = run(tmp_path, "plan-write", plan, "--from-task", t)
        assert r.returncode == 0, r.stderr
        rec = load(tmp_path)
        assert rec["reviewer_model"] == "claude-opus-5"
        assert rec["model_source"] == "transcript"

    def test_b2_disagreement_keeps_the_transcript_and_notes_it(self, tmp_path):
        plan = make_tree(tmp_path)
        t = transcript(tmp_path / "agent-abc.jsonl", ["claude-opus-5"])
        r = run(tmp_path, "plan-write", plan, "--from-task", t, "--reviewer-model", "sonnet")
        assert r.returncode == 0, r.stderr
        assert "disagrees" in r.stderr
        rec = load(tmp_path)
        assert rec["reviewer_model"] == "claude-opus-5"
        assert rec["model_asserted"] == "sonnet"


class TestCallersPassTheModel:
    def test_e_review_md_model_literals_agree(self):
        text = (REPO / ".claude" / "commands" / "review.md").read_text(encoding="utf-8")
        ran = re.search(r"--agent reviewer --model (opus|sonnet|haiku)", text)
        recorded = re.search(r"--reviewer-model (opus|sonnet|haiku)", text)
        assert ran and recorded and ran.group(1) == recorded.group(1)


def sidecar(tmp_path, slug="demo"):
    return reviews(tmp_path) / ("%s.post.jsonl" % slug)


class TestRecordCodeReview:
    def _record_approved(self, tmp_path):
        plan = make_tree(tmp_path)
        run(tmp_path, "plan-write", plan, "--from-review", "-", stdin=APPROVED)
        return plan, (reviews(tmp_path) / "demo.plan.json").read_bytes()

    def _report(self, tmp_path, text):
        report = tmp_path / "report.txt"
        report.write_text(text, encoding="utf-8")
        return report

    def test_c_appends_one_row_and_leaves_the_plan_record_alone(self, tmp_path):
        plan, before = self._record_approved(tmp_path)
        report = self._report(tmp_path, CODE_REVIEW_REQ)
        r = run(tmp_path, "record-code-review", "--report", report, "--plan", plan,
                "--only-non-approving")
        assert r.returncode == 0, r.stderr
        rows = [json.loads(x) for x in sidecar(tmp_path).read_text().splitlines()]
        assert len(rows) == 1
        assert rows[0]["decision"] == "REVISE" and rows[0]["critical_major"] == 1
        assert (reviews(tmp_path) / "demo.plan.json").read_bytes() == before

    def test_c_cannot_review_is_skipped_with_exit_0(self, tmp_path):
        plan, _ = self._record_approved(tmp_path)
        r = run(tmp_path, "record-code-review", "--report",
                self._report(tmp_path, CANNOT), "--plan", plan)
        assert r.returncode == 0 and "SKIPPED" in r.stdout
        assert not sidecar(tmp_path).exists()

    def test_c2_approved_is_logged_with_and_without_the_flag(self, tmp_path):
        plan, _ = self._record_approved(tmp_path)
        report = self._report(tmp_path, APPROVED)
        for extra in ([], ["--only-non-approving"]):
            r = run(tmp_path, "record-code-review", "--report", report, "--plan", plan, *extra)
            assert r.returncode == 0, r.stderr
        rows = [json.loads(x) for x in sidecar(tmp_path).read_text().splitlines()]
        assert [x["decision"] for x in rows] == ["APPROVED", "APPROVED"]

    def test_c3_a_symlinked_reports_dir_is_refused(self, tmp_path):
        plan, _ = self._record_approved(tmp_path)
        outside = tmp_path / "outside"
        outside.mkdir()
        reports = tmp_path / ".claude" / "reports"
        (reports / "reviews" / "demo.plan.json").rename(outside / "demo.plan.json")
        (reports / "reviews").rmdir()
        (reports / "reviews").symlink_to(outside)
        r = run(tmp_path, "record-code-review", "--report",
                self._report(tmp_path, APPROVED), "--plan", plan)
        assert r.returncode != 0 and "symlink" in r.stderr
        assert not list(outside.glob("*.post.jsonl"))

    def test_f_plan_check_ignores_the_sidecar(self, tmp_path):
        plan, _ = self._record_approved(tmp_path)
        sha = load(tmp_path)["plan_sha256"]
        sidecar(tmp_path).write_text(json.dumps(
            {"plan_sha256": sha, "decision": "REJECTED", "critical_major": 5}) + "\n")
        assert run(tmp_path, "plan-check", plan).returncode == 0


def put(tmp_path, name, rec, rows=()):
    (reviews(tmp_path) / name).write_text(json.dumps(rec), encoding="utf-8")
    if rows:
        side = name[:-len(".plan.json")] + ".post.jsonl"
        (reviews(tmp_path) / side).write_text(
            "".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")


def rec(decision, sha, model=None, rounds=None):
    out = {"decision": decision, "score": 93, "plan_sha256": sha,
           "recorded_utc": "2026-12-09T00:00:00Z", "round": len(rounds or []) + 1,
           "rounds": rounds or []}
    if model:
        out["reviewer_model"] = model
    return out


class TestRates:
    def _store(self, tmp_path):
        make_tree(tmp_path)
        put(tmp_path, "a.plan.json", rec("APPROVED", "sa", rounds=[{"decision": "REVISE"}]))
        put(tmp_path, "b.plan.json", rec("APPROVED", "sb"))
        put(tmp_path, "c.plan.json", rec("APPROVED", "sc", "opus"), rows=[
            {"decision": "APPROVED", "critical_major": 0, "plan_sha256": "sc"},
            {"decision": "REJECTED", "critical_major": 3, "plan_sha256": "other"}])
        put(tmp_path, "d.plan.json", rec("APPROVED", "sd", "opus"), rows=[
            {"decision": "REVISE", "critical_major": 2, "plan_sha256": "sd"}])
        (reviews(tmp_path) / "x.ops.json").write_text('{"decision": "REVISE"}')
        (reviews(tmp_path) / "w.plan.json").write_text(json.dumps(rec("WEIRD", "sw")))

    def test_d_exact_numbers(self, tmp_path):
        self._store(tmp_path)
        r = run(tmp_path, "rates")
        assert r.returncode == 0, r.stderr
        lines = {ln.split(" | ")[0]: ln for ln in r.stdout.splitlines() if " | " in ln}
        assert lines["legacy"] == "legacy | 2 | 1/2 50.0% | 0 | - | 1.5"
        assert lines["opus"] == "opus | 2 | 0/2 0.0% | 2 | 1/2 50.0% | 1.0"
        assert "skipped (unreadable decision): 1" in r.stdout
        assert r.stdout.count("(plan changed after approval)") == 1
        assert "excluded: 1" in r.stdout
        assert "indicative, not comparable" in r.stdout
        assert "n<20 in: opus, legacy" in r.stdout
        assert "x.ops" not in r.stdout

    def test_empty_store_says_no_records(self, tmp_path):
        make_tree(tmp_path)
        r = run(tmp_path, "rates")
        assert r.returncode == 0 and r.stdout.strip() == "no records"

    def test_an_invalid_sidecar_row_is_skipped_not_counted(self, tmp_path):
        make_tree(tmp_path)
        put(tmp_path, "a.plan.json", rec("APPROVED", "sa", "opus"), rows=[
            {"decision": "MAYBE", "critical_major": 9, "plan_sha256": "sa"}])
        r = run(tmp_path, "rates")
        assert "skipped (invalid sidecar rows): 1" in r.stdout
        assert "opus | 1 | 0/1 0.0% | 0 | - | 1.0" in r.stdout
