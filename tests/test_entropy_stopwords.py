"""Stopword filter for the advisory entropy scan (gitleaks generic-api-key list)."""
import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from claudekit.security import entropy  # noqa: E402
from claudekit.security.entropy import scan_diff, scan_text, shannon_entropy  # noqa: E402

_AL = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_RNG = random.Random(1234)
VALUE = "A1" + "".join(_RNG.choice(_AL) for _ in range(38))
KEBAB = "my-service-account-v2-prod"
INSIDE = "Zq8vT2mR9kLpdataXwN7sB3"


def _line(name, value, sep=" = "):
    return name + sep + value


def _diff(path, *added):
    body = "".join("+" + a + "\n" for a in added)
    return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
            f"@@ -0,0 +1,{len(added)} @@\n{body}")


def test_kebab_service_account_not_flagged():
    assert shannon_entropy(KEBAB) >= 3.5
    assert scan_text(_line("secret_name", KEBAB), "x") == []
    assert scan_diff(_diff("c.yaml", _line("secret_name", KEBAB, ": ")), []) == []


@pytest.mark.parametrize("v", [
    "prod_service_account_v2_eu", "my.service.account.v2.prod",
    "MY-SERVICE-ACCOUNT-V2-PROD",
])
def test_stopword_variants_not_flagged(v):
    assert shannon_entropy(v) >= 3.5
    assert scan_text(_line("secret_name", v), "x") == []


def test_short_word_inside_random_key_still_flagged():
    low = INSIDE.lower()
    assert not any(w in low for w in entropy._LONG_STOPWORDS)
    assert len(scan_text(_line("client_secret", INSIDE), "x")) == 1


def test_short_word_as_whole_segment_not_flagged():
    # Same key with the short stopword split out as its own segment: the
    # segment branch of the hybrid rule (not the long-word substring) drops it.
    value = "Zq8vT2mR9kLp-data-XwN7sB3"
    assert shannon_entropy(value) >= 3.5
    assert not any(w in value.lower() for w in entropy._LONG_STOPWORDS)
    assert scan_text(_line("client_secret", value), "x") == []


def test_parity_call_expression_not_flagged():
    line = "password = get_password_from_vault" + chr(40) + "x1)"
    assert scan_text(line, "x") == []


def test_random_key_still_flagged():
    assert len(scan_text(_line("api_key_client_secret", VALUE), "x")) == 1


def test_mutant_stopword_check_binds(monkeypatch):
    kebab = _line("secret_name", KEBAB)
    rand = _line("api_key", VALUE)
    short = _line("client_secret", INSIDE)
    assert scan_text(kebab, "x") == []
    with monkeypatch.context() as m:
        m.setattr(entropy, "_SHORT_STOPWORDS", frozenset())
        m.setattr(entropy, "_LONG_STOPWORDS", ())
        assert len(scan_text(kebab, "x")) == 1
    with monkeypatch.context() as m:
        m.setattr(entropy, "_has_stopword", lambda v: False)
        assert len(scan_text(kebab, "x")) == 1
    with monkeypatch.context() as m:
        m.setattr(entropy, "_has_stopword", lambda v: True)
        assert scan_text(rand, "x") == []
    with monkeypatch.context() as m:
        m.setattr(entropy, "_has_stopword",
                  lambda v: any(w in v.lower() for w in entropy._STOPWORDS))
        assert scan_text(short, "x") == []


def _keys():
    rng = random.Random(2024)
    out = []
    for n, alpha in ((20, _AL), (40, _AL + "-_")):
        for _ in range(1500):
            out.append("A1" + "".join(rng.choice(alpha) for _ in range(n - 2)))
    return out


def test_recall_over_random_keys(monkeypatch):
    lines = [_line("api_key", k) for k in _keys()]
    with_list = sum(len(scan_text(x, "x")) for x in lines)
    monkeypatch.setattr(entropy, "_SHORT_STOPWORDS", frozenset())
    monkeypatch.setattr(entropy, "_LONG_STOPWORDS", ())
    without = sum(len(scan_text(x, "x")) for x in lines)
    assert without > 1000
    assert with_list >= 0.995 * without


def test_stopword_data_integrity():
    from claudekit.security._entropy_stopwords import STOPWORDS as S

    assert len(S) == 1446
    assert len(set(S)) == len(S) and list(S) == sorted(S)
    assert all(w == w.lower() and w.split() == [w] for w in S)
    assert min(map(len, S)) == 3
    assert {"account", "service", "md5", "act-"} <= set(S)


def _perf_budget_s():
    # 2 s plain; line tracing (pytest-cov, debuggers) slows scan_text ~4x on CI.
    traced = sys.gettrace() is not None or "coverage" in sys.modules
    return 10.0 if traced else 2.0


def test_stopword_perf_budget():
    # Linear scan of 3000 lines takes <1 s plain; a quadratic blow-up blows any budget here.
    text = "\n".join(_line("api_key", k[:25]) for k in _keys()[:3000])
    t = time.perf_counter()
    scan_text(text, "x")
    assert time.perf_counter() - t < _perf_budget_s()
