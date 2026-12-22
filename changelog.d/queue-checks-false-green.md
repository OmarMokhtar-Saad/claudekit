### Fixed
- A queue bisect job naming `checks:` ids on a runner without `checks_script` is now an infra fault
  (requeued, not bisected) instead of green with nothing run.
- The run log says why the suite was skipped after a red or infra-fault checks pass.
