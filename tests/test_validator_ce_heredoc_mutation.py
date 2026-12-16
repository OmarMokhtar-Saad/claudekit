"""Red proof for the CE heredoc table: mutants of the validator must flip rows.

A table that has only ever been green is not evidence. M1 removes quoted-body stripping (allow
rows must flip to refuse), M2 strips unquoted bodies too (refuse rows must flip to allow), and an
unmutated reload must flip nothing (the harness itself is not the source of flips).
"""

from validator_helpers.ce_heredoc_cases import CASES, M1_ALLOW_ROWS
from validator_helpers.gate_scripts import holed, load_validator
from validator_tree_helpers import mutated_validator, replace_once

MODES = ("safe", "unsafe")
M1_OLD = "for line in _split_unquoted_newlines(_strip_quoted_heredoc_bodies(command)):"
M1_NEW = "for line in _split_unquoted_newlines(command):"
M2_QUOTE = (r"""(?:'([^']*)'|"([^"]*)")""",
            r"""(?:'([^']*)'|"([^"]*)"|([A-Za-z_][A-Za-z_0-9]*))""")
M2_DELIM = ("delim = match.group(2) if match.group(2) is not None else match.group(3)",
            "delim = match.group(2) or match.group(3) or match.group(4)")


def _verdicts(entry, name):
    """{(cid, mode): 'A'|'R'} for every row under the module loaded from `entry`."""
    module = load_validator(name, entry)
    out = {}
    for case in CASES:
        for mode in MODES:
            validator = (module.CommandValidator() if mode == "safe"
                         else module.CommandValidator(safe_mode=False))
            out[(case.cid, mode)] = "A" if validator.validate(case.command)[0] else "R"
    return out


def _flipped(mutant, baseline, frm, to):
    return {k for k, v in mutant.items() if baseline[k] == frm and v == to}


def _sub(tmp_path, name):
    (tmp_path / name).mkdir()
    return tmp_path / name


def _baseline(tmp_path):
    return _verdicts(mutated_validator(_sub(tmp_path, "base"), lambda files: None), "cv_ce_base")


def test_an_unmutated_reload_flips_nothing(tmp_path):
    base = _baseline(tmp_path)
    again = _verdicts(mutated_validator(_sub(tmp_path, "again"), lambda files: None), "cv_ce_again")
    assert again == base
    assert {k: v for k, v in base.items() if v != "A"}  # table has refuse rows to flip


def test_m1_without_stripping_flips_the_allow_rows(tmp_path):
    base = _baseline(tmp_path)
    mutant = _verdicts(holed(_sub(tmp_path, "m1"), M1_OLD, M1_NEW), "cv_ce_m1")
    flipped = _flipped(mutant, base, "A", "R")
    expected = {(cid, mode) for cid in M1_ALLOW_ROWS for mode in MODES}
    assert flipped >= expected, sorted(expected - flipped)
    assert not _flipped(mutant, base, "R", "A")


def test_m2_stripping_unquoted_bodies_flips_a_refuse_row(tmp_path):
    base = _baseline(tmp_path)

    def edit(files):
        replace_once(files, *M2_QUOTE)
        replace_once(files, *M2_DELIM)

    mutant = _verdicts(mutated_validator(_sub(tmp_path, "m2"), edit), "cv_ce_m2")
    flipped = _flipped(mutant, base, "R", "A")
    assert len(flipped) >= 1, "M2 flipped no refuse row: the table cannot see unquoted stripping"
    # H09 (`sh <<EOF`) is now refused by the ask tier, so stripping its body no longer flips it.
    assert flipped >= {("H13", "safe"), ("H13", "unsafe")}, sorted(flipped)
