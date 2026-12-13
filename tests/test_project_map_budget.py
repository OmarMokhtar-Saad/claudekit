"""Incremental refresh, lazy show and size-cap tests for project-map.py."""
import os

from _project_map_helpers import make_project, map_lines, map_text, run, summary, write


def test_incremental(tmp_path):
    project = make_project(tmp_path)
    first = summary(run(["build"], project))
    # the binary file is read (refreshed) but never listed
    assert first["refreshed"] == first["files"] + 1 and first["files"] > 5
    before = map_lines(project)
    second = summary(run(["build"], project))
    assert second["refreshed"] == 0 and second["reused"] == first["files"] + 1
    write(project, "pkg/a.py", '"""Alpha CHANGED."""\n')
    third = summary(run(["build"], project))
    assert third["refreshed"] == 1
    after = map_lines(project)
    diff = [ln for ln in after[3:] if ln not in before]
    assert diff == ["pkg/a.py -- Alpha CHANGED."]
    os.utime(str(project / "pkg" / "b.py"), (12345, 12345))
    assert summary(run(["build"], project))["refreshed"] == 0
    (project / "docs" / "two.md").unlink()
    dropped = summary(run(["build"], project))
    assert dropped["dropped"] == 1 and "docs/two.md" not in map_text(project)
    write(project, "docs/three.md", "# Three\n")
    assert summary(run(["build"], project))["refreshed"] == 1


def test_lazy_show(tmp_path):
    project = make_project(tmp_path)
    proc = run(["show"], project)
    assert proc.returncode == 0 and "pkg/a.py -- Alpha module for tests." in proc.stdout
    write(project, "pkg/a.py", '"""Alpha v2."""\n')
    assert "pkg/a.py -- Alpha v2." in run(["show"], project).stdout
    mp = project / ".claude" / "project-map.md"
    cp = project / ".claude" / "project-map.cache.json"
    snap = (mp.read_bytes(), mp.stat().st_mtime_ns, cp.read_bytes(), cp.stat().st_mtime_ns)
    run(["show"], project)
    assert snap == (mp.read_bytes(), mp.stat().st_mtime_ns, cp.read_bytes(),
                    cp.stat().st_mtime_ns)


def _many(tmp_path):
    project = tmp_path / "big"
    for d in range(30):
        for f in range(20):
            write(project, "mod%02d/sub/file%02d.py" % (d, f), "# Purpose of file %d\n" % f)
    return project


def test_size_cap(tmp_path):
    project = _many(tmp_path)
    run(["build"], project)
    assert len(map_text(project).encode()) <= 12000
    small = run(["show", "--max-bytes", "2000"], project)
    assert small.returncode == 0 and len(small.stdout.encode()) <= 2000
    assert "Project map" in small.stdout and "/ -- " in small.stdout
    assert " files (" in small.stdout
    for d in range(30):
        assert "mod%02d/" % d in small.stdout
    assert run(["show", "--max-bytes", "2000"], project).stdout == small.stdout
    drill = run(["show", "--path", "mod03"], project)
    assert "mod03/sub/file00.py -- Purpose of file 0" in drill.stdout
    assert len(drill.stdout.encode()) <= 12000
    floor = run(["show", "--max-bytes", "10"], project)
    assert "Project map" in floor.stdout and len(floor.stdout.encode()) <= 1000
    env = run(["show"], project, extra_env={"CLAUDEKIT_MAP_MAX_BYTES": "3000"})
    assert len(env.stdout.encode()) <= 3000
