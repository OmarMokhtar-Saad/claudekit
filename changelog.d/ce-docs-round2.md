### Docs
- git-workflow now includes a CI watch loop after a push: `gh pr checks --watch --fail-fast`, read `--log-failed`, and rerun a suspected flake with `--failed` once only; finishing-a-development-branch points to it.
- verification-before-completion adds four checklist items: check agent reports against the diff, rerun the original symptom, prove a regression test red-green, and tick every requirement.
