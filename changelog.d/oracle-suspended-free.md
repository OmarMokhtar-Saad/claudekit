### Fixed
- The G1 oracle no longer charges a try when the Pro slept during a run or stayed unreachable past
  the cap: the run is re-run free, up to 3 times per entry (`free_losses`), then charged as before.
  Rollback note: reverted code rejects journals that carry `free_losses`; with the dispatcher
  stopped, drop that key from each entry in `<state_dir>/oracle/<repo>.json` first.
