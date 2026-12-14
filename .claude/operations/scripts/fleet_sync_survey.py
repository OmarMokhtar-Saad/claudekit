"""fleet-sync survey: digest, novelty and live-reference scans of superseded skills."""
import hashlib
import os
from typing import Dict, List, Optional, Tuple

from fleet_sync_config import ROOT, SUPERSEDED


def tree_digest(path):
    h = hashlib.sha256()
    for root, dirs, files in os.walk(path):
        dirs.sort()
        for f in sorted(files):
            fp = os.path.join(root, f)
            h.update(os.path.relpath(fp, path).encode())
            with open(fp, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


def novelty_pct(local_dir, survey_entry):
    """Novel-line share of the local copy against the modal fleet snapshot.

    The plan says "vs the old kit version", but claudekit no longer ships these skills
    -- that is what the rename means -- so there is no old kit to diff against. The
    modal fleet copy is the available stand-in and a better one: when 11 of 12 projects
    are byte-identical, that IS the pristine version, measured rather than assumed.
    """
    import difflib
    modal_h, snap, n = survey_entry
    if modal_h is None or not snap:
        return 100.0, "no fleet baseline to compare against -- not deleting blind"
    if tree_digest(local_dir) == modal_h:
        return 0.0, f"identical to the modal fleet copy ({n} projects)"
    worst, worst_file = 0.0, None
    local = {}
    for root, dirs, files in os.walk(local_dir):
        for f in files:
            fp = os.path.join(root, f)
            local[os.path.relpath(fp, local_dir)] = open(
                fp, encoding="utf-8", errors="replace").read()
    for fn in sorted(set(snap) | set(local)):
        if fn not in snap or fn not in local:
            return 100.0, f"{fn} exists on only one side"
        A, B = snap[fn].splitlines(), local[fn].splitlines()
        sm = difflib.SequenceMatcher(None, A, B, autojunk=False)
        novel = sum(j2 - j1 for tag, i1, i2, j1, j2 in sm.get_opcodes()
                    if tag in ("insert", "replace"))
        pct = 100.0 * novel / max(1, len(B))
        if pct > worst:
            worst, worst_file = pct, fn
    return worst, (f"{worst:.1f}% novel vs modal in {worst_file}" if worst_file
                   else "no novel lines vs modal")


def live_references(project, skill):
    """Files under .claude/ that still LOAD this skill by name.

    The plan's diff-guard asks whether the local copy was customised. It does not ask
    the question that actually breaks a fleet: whether anything still loads the skill.
    Measured before the first delete -- three of the six superseded skills are named in
    84 Skill Loading directives across the fleet, and downstream registries carry no
    `renamed` alias map to resolve the old name once the directory is gone.
    """
    import re
    base = os.path.join(ROOT, project, ".claude")
    pat = re.compile(r"(?<![\w-])%s(?![\w-])" % re.escape(skill))
    out = []
    for sub in ("agents", "commands", "hooks", "modes"):
        d = os.path.join(base, sub)
        if not os.path.isdir(d):
            continue
        for root, _, files in os.walk(d):
            for f in sorted(files):
                fp = os.path.join(root, f)
                try:
                    if pat.search(open(fp, encoding="utf-8", errors="replace").read()):
                        out.append(os.path.relpath(fp, base))
                except Exception:
                    pass
    return out


def survey_superseded(projects):
    """Per superseded skill: the modal copy's CONTENT, plus how many projects share it.

    Content, not a path. The first version cached the modal copy's DIRECTORY and the
    real run then deleted it -- so the second project compared against a directory the
    first project had already removed, and crashed. A snapshot cannot be invalidated by
    the deletes it exists to authorise.
    """
    out: Dict[str, Tuple[Optional[str], Dict[str, str], int]] = {}
    for dup in SUPERSEDED:
        variants: Dict[str, List[str]] = {}
        for p in projects:
            d = os.path.join(ROOT, p, ".claude", "skills", dup)
            if os.path.isdir(d):
                variants.setdefault(tree_digest(d), []).append(d)
        if not variants:
            out[dup] = (None, {}, 0)
            continue
        modal_h, modal_dirs = max(variants.items(), key=lambda kv: len(kv[1]))
        snap = {}
        for root, dirs, files in os.walk(modal_dirs[0]):
            for f in files:
                fp = os.path.join(root, f)
                snap[os.path.relpath(fp, modal_dirs[0])] = open(
                    fp, encoding="utf-8", errors="replace").read()
        out[dup] = (modal_h, snap, len(modal_dirs))
    return out
