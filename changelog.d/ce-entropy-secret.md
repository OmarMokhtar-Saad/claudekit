### Security
- Added an advisory entropy-based secret warning on `git commit` (`claudekit.security.entropy`, `python3 -m claudekit.security scan-entropy`). It never blocks and never prints the value. Suppress with `ck-allow-entropy` on the line, `.entropy-allow` globs, or path entries in `.gitleaksignore`.
