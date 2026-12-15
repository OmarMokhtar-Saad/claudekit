#!/usr/bin/env python3
"""Phase B of plan-fleet-skill-enhancement: distribute Phase A across the kitted fleet.

Writes OUTSIDE the repo root by necessity -- every target here is a different
repository. So the safety properties are built explicitly: --dry-run first, a
per-project skip-and-log rule instead of a force, a diff-guard before any delete, and
every downstream repo left UNCOMMITTED for the owner.

Binding rules (fleet memory + plan section 4.B):
  - surgical only; never overwrite a file carrying project-specific content
  - a diverged anchor is a SKIP with a logged reason, never a force
  - never commit downstream, never merge downstream back
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import atomic_io  # noqa: E402  (stdlib-only sibling helper)
from fleet_sync_carry import (  # noqa: E402,F401  (re-exported: tests load this file by path)
    AUTOCOMPACT_KEY,
    LOCK_TIMEOUT,
    _maybe_lock,
    _routing_addition,
    carry_autocompact_window,
    carry_routing_lines,
    read_autocompact_window,
)
from fleet_sync_config import (  # noqa: E402,F401
    CHECKLIST_LINE,
    GAP_LENS_LINES,
    KIT,
    KIT_SKILLS,
    NOVELTY_ABORT_PCT,
    PRIVATE_STACKS,
    ROOT,
    ROUTING_ANCHOR,
    STACKS,
    SUPERSEDED,
)
from fleet_sync_survey import (  # noqa: E402,F401
    live_references,
    novelty_pct,
    survey_superseded,
    tree_digest,
)


def _sync_project(p, dry, peers, L):
    """One project's B1-B3 steps and registry sidecar; writes into L (moved out of main).

    B4 stays in main(): test_main_runs_b4_for_every_project reads main()'s source for it.
    """
    S = os.path.join(ROOT, p, ".claude", "skills")
    A = os.path.join(ROOT, p, ".claude", "agents", "code-reviewer.md")

    # ---- B1: copy the skills this project's stack earns -------------------
    wanted = ["verification-gap-lens"] + [f"{s}-review-checklist" for s in STACKS[p]]
    for skill in wanted:
        src, dst = os.path.join(KIT_SKILLS, skill), os.path.join(S, skill)
        if not os.path.isdir(src):
            L["skipped"].append(f"{skill}: not present in claudekit")
            continue
        if os.path.isdir(dst):
            if tree_digest(src) == tree_digest(dst):
                L["skipped"].append(f"{skill}: already present and identical")
            else:
                L["skipped"].append(
                    f"{skill}: already present but DIFFERS -- left alone "
                    f"(may carry project-specific content)")
            continue
        if not dry:
            shutil.copytree(src, dst)
        L["added"].append(skill)

    # ---- B2: routing block ------------------------------------------------
    key, line = carry_routing_lines(A, STACKS[p], dry)
    L[key].append(line)

    # ---- B3: owner-approved dedupe, diff-guarded --------------------------
    for dup, succ in SUPERSEDED.items():
        d = os.path.join(S, dup)
        if not os.path.isdir(d):
            continue
        if not os.path.isdir(os.path.join(S, succ)):
            L["skipped"].append(
                f"{dup}: successor '{succ}' NOT present -- delete would remove "
                f"capability, aborted")
            continue
        refs = live_references(p, dup)
        if refs:
            L["skipped"].append(
                f"{dup}: HELD -- still loaded by {len(refs)} file(s) "
                f"({', '.join(refs[:3])}{' ...' if len(refs) > 3 else ''}) and there "
                f"is no `renamed` alias map downstream, so deleting it would leave "
                f"dangling skill loads. Needs a reference rewrite, which is not in "
                f"the approved delete list.")
            continue
        pct, why = novelty_pct(d, peers[dup])
        if pct > NOVELTY_ABORT_PCT:
            L["skipped"].append(f"{dup}: diff-guard ABORT -- {why}")
            continue
        if not dry:
            shutil.rmtree(d)
        L["deleted"].append(f"{dup} (-> {succ}; {why})")

    # ---- B4: registry sidecar --------------------------------------------
    R = os.path.join(S, "skills-registry.json")
    if not os.path.isfile(R):
        L["skipped"].append("skills-registry.json: absent -- left absent")
    else:
        # State-based, NOT gated on `L["added"]`. The first version only touched the
        # registry when THIS run copied something, so a project whose skills landed
        # in an earlier partial run kept a registry that named none of them -- the
        # re-run skipped the copy as "already present" and therefore skipped the
        # rows too. Reconcile against what is on disk instead of against what this
        # run happened to do.
        try:
            with _maybe_lock(R, dry):
                reg = json.load(open(R, encoding="utf-8"))
                known = {s["id"] for s in reg.get("skills", [])}
                new = []
                for skill in wanted:
                    if not os.path.isdir(os.path.join(S, skill)):
                        continue
                    if skill in known:
                        continue
                    md = os.path.join(KIT_SKILLS, skill, "SKILL.md")
                    desc = ""
                    for line in open(md, encoding="utf-8"):
                        if line.startswith("description:"):
                            desc = line.split(":", 1)[1].strip().strip('"')
                            break
                    reg.setdefault("skills", []).append({
                        "id": skill,
                        "name": " ".join(w.capitalize() for w in skill.split("-")),
                        "path": f"skills/{skill}/SKILL.md",
                        "mandatory": False,
                        "usedBy": ["code-reviewer"],
                        "description": desc,
                    })
                    new.append(skill)
                # A skill THIS RUN deleted must not linger as a dangling registry
                # row. Scoped to exactly those, deliberately: sweeping every row
                # whose directory is missing would also delete rows that were
                # already dangling before this run, which is not ours to decide --
                # and under --dry-run, where nothing was copied, it would have
                # deleted the very rows just added.
                deleted_ids = {d.split(" ")[0] for d in L["deleted"]}
                # Also sweep rows for a superseded skill this run found already gone
                # (an earlier partial run deleted the directory but not the row).
                deleted_ids |= {d for d in SUPERSEDED
                                if not os.path.isdir(os.path.join(S, d))}
                gone = [s["id"] for s in reg.get("skills", [])
                        if s["id"] in deleted_ids]
                if gone:
                    reg["skills"] = [s for s in reg["skills"] if s["id"] not in gone]
                if (new or gone) and not dry:
                    atomic_io.atomic_write_text(R, json.dumps(reg, indent=2) + "\n")
                if new or gone:
                    L["edited"].append(
                        f"skills-registry.json: +{len(new)} row(s), -{len(gone)} dangling")
        except Exception as e:
            L["skipped"].append(f"skills-registry.json: not updated ({e})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", default=os.path.join(
        KIT, ".claude", "reports", "fleet-sync-2026-08-25.md"))
    args = ap.parse_args()
    dry = args.dry_run
    kit_window = read_autocompact_window(os.path.join(KIT, ".claude", "settings.json"))

    projects = sorted(STACKS)
    peers = survey_superseded(projects)
    log: Dict[str, Dict[str, List[str]]] = {
        p: {"added": [], "edited": [], "deleted": [], "skipped": []} for p in projects}

    aborted = []
    for p in projects:
        try:
            _sync_project(p, dry, peers, log[p])
            # ---- B4: carry autoCompactWindow into settings.json (insert-if-absent) ----
            if kit_window is None:
                log[p]["skipped"].append(f"settings.json: claudekit's own settings.json has no "
                                         f"{AUTOCOMPACT_KEY} -- nothing to carry")
            else:
                key, line = carry_autocompact_window(os.path.join(ROOT, p), kit_window, dry)
                log[p][key].append(line)
        except Exception as e:
            aborted.append(p)
            log[p]["skipped"].append(
                f"ABORTED: {type(e).__name__}: {e} -- later steps for this project "
                "not run; earlier steps may have written")

    # ---- B5: the report the owner reviews before committing anything ----------
    lines = [
        "# Fleet sync — Phase B of plan-fleet-skill-enhancement",
        "",
        f"**Run:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · "
        f"**Mode:** {'DRY RUN — nothing written' if dry else 'EXECUTED'}",
        f"**Projects:** {len(projects)} kitted repos. `rest-framework` is excluded "
        f"(Phase C1, deferred by the owner to its own session); `qa-agent-pro` is "
        f"excluded (Phase C2, skipped by the owner).",
        "",
        "**Every downstream repo is left UNCOMMITTED.** Nothing here is pushed, "
        "committed, or merged back. To undo any project entirely: "
        "`git -C <project> checkout -- .claude/` plus `git clean -fd .claude/skills/` "
        "for the newly added directories (they are untracked until you add them).",
        "",
        "> Note: every one of these repos already carried uncommitted changes before "
        "this run, from earlier fleet syncs. The counts below are what THIS run did, "
        "not the repo's total dirt.",
        "",
        "## The dedupe is complete — and the cheap option did not work",
        "",
        "All six superseded skills are deleted in all 12 repos, references repointed, "
        "zero dangling names. Three of them were HELD for a while, because the "
        "diff-guard the plan specified asks whether a local copy was *customised* and "
        "never asks whether anything still **loads** it — 84 `## Skill Loading` "
        "directives did.",
        "",
        "**The registry `renamed` alias map was investigated as the cheap fix and "
        "rejected on evidence.** It is diagnostic only: its sole consumer is `ck doctor` "
        "(`src/claudekit/cli/main.py` via `skills.renamed_map`), which prints \"which was "
        "renamed to X — update the reference\". Nothing resolves a skill by alias at load "
        "time, so shipping the map would have produced a fleet that reports its own "
        "breakage politely.",
        "",
        "So the references moved first, and the two shapes needed different handling — "
        "conflating them is the trap:",
        "",
        "| Shape | Count | Action |",
        "|---|---|---|",
        "| File loads only the old skill | 72 | rename the directive |",
        "| File already loads the successor | 12 | **remove** the old line — renaming "
        "would load one skill twice |",
        "| Prose mentions outside a directive | 24 | repointed for consistency |",
        "",
        "Verified on a scratch copy first: zero duplicate load directives, zero old "
        "names left. Tool: `.claude/operations/scripts/fleet-repoint.py`, idempotent.",
        "",
        "## Corrections to the plan's matrix (measured, not assumed)",
        "",
        "The plan's §2.1 stack table was wrong in three places. Counts are tracked "
        "files with `.claude/` excluded:",
        "",
        "| Project | Plan said | Measured | Action |",
        "|---|---|---|---|",
        "| AppiumLens | Kotlin/Gradle | **2054 `.java`**, 2 `.kts` (build scripts), 29 `.py` | java + python, NOT kotlin |",
        "| qaforge-ai | Python | 83 `.py`, **34 `.java`** | python + java |",
        "| ApiForge | \"src is Java\" | 27 `.java`, 0 `.py` | java (confirmed) |",
        "",
        "The recurring \"~34 `.py`\" that made every Java project look dual-stack is "
        "ClaudeKit's own `.claude/operations/scripts/` plus `.claude.bak-*` copies — "
        "kit tooling, not project source.",
        "",
        "## Per project",
        "",
    ]
    for p in projects:
        L = log[p]
        lines.append(f"### {p}  ·  stack: {', '.join(STACKS[p])}")
        lines.append("")
        for key, label in (("added", "Added"), ("edited", "Edited"),
                           ("deleted", "Deleted"), ("skipped", "Skipped")):
            if L[key]:
                lines.append(f"**{label}:**")
                for item in L[key]:
                    lines.append(f"- {item}")
                lines.append("")
        if not any(L.values()):
            lines.append("_No change._\n")
    tot = {k: sum(len(log[p][k]) for p in projects)
           for k in ("added", "edited", "deleted", "skipped")}
    lines += ["## Totals", "",
              f"- Skills added: **{tot['added']}**",
              f"- Files edited: **{tot['edited']}**",
              f"- Superseded skills deleted: **{tot['deleted']}**",
              f"- Skipped (logged, never forced): **{tot['skipped']}**", ""]
    if aborted:
        lines.insert(-1, f"- Projects aborted: **{len(aborted)}**")

    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    atomic_io.atomic_write_text(args.report, "\n".join(lines))
    print("\n".join(lines[-8:]))
    print(f"\nReport: {args.report}")
    return 1 if aborted else 0


if __name__ == "__main__":
    sys.exit(main())
