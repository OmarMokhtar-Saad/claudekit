### Added
- The queue runner's `slot_dir` key (default empty = off) makes a job take one machine-wide test slot (a `flock` on a `slot-*` file in that folder) before it runs tests, and run them at `nice -n 15`. The wait renews the lease and is left out of `duration_s` and the suite timeout.
