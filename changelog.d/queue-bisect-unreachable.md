### Fixed
- Queue: an unreachable Pro no longer aborts a bisect with a charge. The bisect waits up to
  `unreachable_cap_s`, then aborts with no attempt charged.
- Queue: a Pro that sleeps past its lock lease is not declared lost on the first stale sighting after it
  wakes; the lease must be stale at two polls in a row.
- Queue: a Pro that sleeps during the suite reports `suspended` instead of red; the batch is requeued free
  and a suspended bisect run is rerun.
