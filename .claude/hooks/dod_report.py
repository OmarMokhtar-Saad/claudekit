"""dod_report: Stop-message wording for dod-stop-gate.py (imported by it)."""

ADVISORY = ("dod-stop-gate: context at or above CK_CONTEXT_WARN; "
            "Stop block downgraded to advisory")


def verify_message(edits, has_receipts, test_failed):
    """The verification sentence for a red transcript (edits, no passing receipt)."""
    if test_failed:
        why = "the latest test run failed (a later lint or reviewer pass does not clear it)"
    elif has_receipts:
        why = "the last verification run failed"
    else:
        why = "no verification ran after the last edit"
    files = len({e[1] for e in edits})
    return ("dod-stop-gate: code files were edited this session (%d files, last: %s) "
            "and %s. Run the tests/lint, or say why not and stop again - this blocks "
            "once." % (files, edits[-1][1], why))


def advisory(blocks, warns):
    """The downgraded message when context is hot."""
    return ADVISORY + "".join("; " + f for f in blocks + warns)


def compose(verify_msg, blocks, warns):
    """(exit_code, message) from the verification sentence and the new check findings."""
    tail = "\nAlso (warning): " + "; ".join(warns) if warns else ""
    if verify_msg:
        return 2, verify_msg + "".join("\n- " + b for b in blocks) + tail
    if blocks:
        return 2, ("dod-stop-gate: " + "; ".join(blocks)
                   + ". Fix it, or say why not and stop again - this blocks once." + tail)
    if warns:
        return 0, "dod-stop-gate (advisory): " + "; ".join(warns)
    return 0, ""
