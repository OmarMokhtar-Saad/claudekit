### Fixed
- The Bash command guard's `git restore` check was quadratic on a command with many repeated `git` words; it now scans each segment once, with the same verdicts.
