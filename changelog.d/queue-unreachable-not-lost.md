### Fixed
- Queue: an unreachable Pro runner no longer counts as a lost batch. The dispatcher waits
  (`unreachable_cap_s`), collects results finished during the outage, charges no attempt for a building or testing batch,
  builds nothing while the runner does not answer, and marks hand-merged failed entries as merged.
