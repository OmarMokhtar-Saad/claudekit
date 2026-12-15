"""ck doctor: wrong-typed or non-UTF-8 config is a failing check, not a traceback."""
import json
import re

import pytest
from test_doctor_json import BASH, ck, install

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")

BAD = b"\xff\xfe\x00bad"
CASES = [
    ("hooks/config.json", b"[]"),
    ("hooks/config.json", b'{"project": []}'),
    ("settings.json", BAD),
    ("hooks/config.json", BAD),
    ("settings.json", b"[]"),
    ("settings.json", b'{"hooks": []}'),
]


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    return install(tmp_path_factory.mktemp("bad"), "--full")


@pytest.mark.parametrize("rel,payload", CASES)
def test_doctor_reports_a_failing_check_instead_of_a_traceback(project, rel, payload):
    """Old behaviour: AttributeError/UnicodeDecodeError traceback, rc 1, no verdict line
    (human mode); `--json` gave checks: [] and verdict 'doctor failed: ...'."""
    target = project / ".claude" / rel
    original = target.read_bytes()
    try:
        target.write_bytes(payload)
        human = ck("doctor", cwd=project)
        assert "Traceback" not in human.stdout + human.stderr
        assert human.returncode == 1
        last = human.stdout.strip().splitlines()[-1]
        assert re.match(r"^FAIL .+ — next: .+$", last), last
        out = ck("doctor", "--json", cwd=project)
        assert "Traceback" not in out.stderr
        data = json.loads(out.stdout)
        assert data["checks"]
        assert not data["verdict"].startswith("doctor failed")
        assert any(c["status"] == "fail" and
                   c["name"].startswith(("settings.json", "Hooks config.json"))
                   for c in data["checks"])
    finally:
        target.write_bytes(original)
