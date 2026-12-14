### Docs
- git-workflow and finishing-a-development-branch now include a CI watch loop after a push: `gh pr checks --watch --fail-fast`, read `--log-failed`, and rerun a suspected flake with `--failed` once only.
- verification-before-completion adds four checklist items: check agent reports against the diff, rerun the original symptom, prove a regression test red-green, and tick every requirement.
