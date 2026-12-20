from __future__ import annotations

import pytest

from claudekit.queue import staging
from tests.queue_flow.helpers.dispatch_fakes import FakeRunEnv
from tests.queue_flow.helpers.gitfix import GitFix

BID = "b-20261220-abc123"


@pytest.fixture
def fix(tmp_path):
    return GitFix(tmp_path)


def parents(fix, sha):
    return fix.git("rev-list", "--parents", "-n1", sha, cwd=fix.clone).split()[1:]


def test_three_prs_merge_in_order_and_push(fix):
    shas = [fix.make_pr(n, {f"f{n}.txt": f"{n}\n"}) for n in (1, 2, 3)]
    res = staging.build(fix.staging(), "main", list(zip((1, 2, 3), shas)), BID, push=True)
    assert res.merged == [1, 2, 3] and not res.conflicts and not res.moved
    pushed = fix.git("rev-parse", f"refs/heads/queue/batch-{BID}", cwd=fix.origin).strip()
    assert pushed == res.staging_sha
    chain = fix.git("rev-list", "--first-parent", "--merges", res.staging_sha, cwd=fix.clone)
    assert len(chain.split()) == 3
    assert all(len(parents(fix, c)) == 2 for c in chain.split())
    second_parents = [parents(fix, c)[1] for c in reversed(chain.split())]
    assert second_parents == shas
    assert not (fix.root / f"clone-wt-batch-{BID}").exists()


def test_conflict_leaves_pr_out_without_markers(fix):
    s1 = fix.make_pr(1, {"shared.txt": "one\nTWO-A\nthree\n"})
    s2 = fix.make_pr(2, {"shared.txt": "one\nTWO-B\nthree\n"})
    s3 = fix.make_pr(3, {"other.txt": "x\n"})
    res = staging.build(fix.staging(), "main", [(1, s1), (2, s2), (3, s3)], BID, push=False)
    assert res.merged == [1, 3] and res.conflicts == [2]
    tree = fix.git("show", f"{res.staging_sha}:shared.txt", cwd=fix.clone)
    assert tree == "one\nTWO-A\nthree\n" and "<<<<" not in tree
    assert not (fix.root / f"clone-wt-batch-{BID}").exists()


def test_moved_head_is_excluded(fix):
    s1 = fix.make_pr(1, {"a1.txt": "1\n"})
    res = staging.build(fix.staging(), "main", [(1, "f" * 40)], BID, push=True)
    assert res.moved == [1] and res.merged == [] and res.staging_sha == fix.trunk_sha()
    assert f"queue/batch-{BID}" not in fix.origin_refs()
    assert s1 != "f" * 40


def test_no_push_leaves_no_batch_ref(fix):
    s1 = fix.make_pr(1, {"a1.txt": "1\n"})
    res = staging.build(fix.staging(), "main", [(1, s1)], BID, push=False)
    assert res.merged == [1]
    assert "queue/batch-" not in fix.origin_refs()


def test_push_argv_has_no_force_and_token_not_in_argv(fix):
    s1 = fix.make_pr(1, {"a1.txt": "1\n"})
    calls = []

    def spy(argv, cwd, timeout, env, stdin):
        calls.append(list(argv))
        from claudekit.queue.dispatch_ports import subprocess_run
        return subprocess_run(argv, cwd, timeout, env, stdin)

    staging.build(fix.staging(spy), "main", [(1, s1)], BID, push=True)
    pushes = [a for a in calls if "push" in a]
    assert len(pushes) == 1
    assert not any(x in ("--force", "-f", "--force-with-lease") or x.startswith("+")
                   for x in pushes[0])
    assert "credential.helper=!gh auth git-credential" in pushes[0]


def test_bad_ids_refused_before_any_process():
    from claudekit.queue.staging_git import GitStaging, StagingGitError
    run = FakeRunEnv()
    git = GitStaging(__import__("pathlib").Path("/x"), run, {})
    for call in (lambda: git.open_tree("bad", "a" * 40), lambda: git.diff("a", "b"),
                 lambda: git.fetch_trunk("--upload-pack=x")):
        with pytest.raises(StagingGitError):
            call()
    assert run.calls == []
