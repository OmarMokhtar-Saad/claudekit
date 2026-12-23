### Queue
- Added: the batch size adapts: a red batch halves the next one, each green one grows it
  back by one up to `batch_cap`. `--dry-run` shows `cap_reason`. Turn off with `adaptive_window: 0`.
