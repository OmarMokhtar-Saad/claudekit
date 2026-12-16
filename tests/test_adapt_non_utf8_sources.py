"""adapt never writes a command derived from undecodable bytes (ce2-new row 2)."""
import json
import os
import sys
import warnings

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_adapt import ck, config_of, out, pristine_kit, project  # noqa: E402,F401

from claudekit import adapt  # noqa: E402

BAD_WORKFLOW = b"jobs:\n  t:\n    steps:\n      - run: pytest \xff -q\n"
BAD_MAKEFILE = b"# caf\xe9\ntest:\n\techo t\n"


def _workflow(root, data=BAD_WORKFLOW):
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True, exist_ok=True)
    (wf / "ci.yml").write_bytes(data)


def _no_replacement_char(value):
    if isinstance(value, dict):
        return all(_no_replacement_char(v) for v in value.values())
    if isinstance(value, list):
        return all(_no_replacement_char(v) for v in value)
    return "\ufffd" not in str(value)


def test_non_utf8_workflow_line_is_not_written_as_a_command(tmp_path):
    _workflow(tmp_path)
    with pytest.warns(UserWarning, match="not valid UTF-8"):
        commands = adapt.detect(tmp_path).commands
    assert "test_cmd" not in commands
    assert _no_replacement_char(commands)


def test_non_utf8_makefile_is_ignored_with_warning(tmp_path):
    (tmp_path / "Makefile").write_bytes(BAD_MAKEFILE)
    with pytest.warns(UserWarning, match="not valid UTF-8"):
        commands = adapt.detect(tmp_path).commands
    assert "test_cmd" not in commands


def test_valid_utf8_non_ascii_still_works(tmp_path):
    (tmp_path / "Makefile").write_text("# caf\u00e9\ntest:\n\techo t\n", encoding="utf-8")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        commands = adapt.detect(tmp_path).commands
    assert commands["test_cmd"] == "make test"


def test_unused_sources_are_not_read(tmp_path):
    (tmp_path / "build.gradle").write_bytes(b"// \xff\n")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        commands = adapt.detect(tmp_path).commands
    assert commands["build_cmd"] == "gradle build"


def test_end_to_end_config_json_has_no_replacement_character(project):  # noqa: F811
    _workflow(project)
    proc = ck("adapt", str(project))
    assert proc.returncode == 0, out(proc)
    # config.json is written with ensure_ascii=True: U+FFFD would appear as the
    # text \ufffd, never as bytes, so decode the JSON and inspect the values.
    config = json.loads(config_of(project).read_text(encoding="utf-8"))
    assert _no_replacement_char(config)
    assert config["project"].get("test_cmd") != "pytest \ufffd -q"
