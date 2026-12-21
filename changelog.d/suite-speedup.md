### Queue
- New runner setting `suite_workers` (default 0, off): when set, the queue runner runs the suite in CI's two passes (parallel, then the `serial` tests alone) under one timeout.
