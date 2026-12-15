### Fixed
- `dod-stop-gate.py` credits a test run only when a shell segment starts with the runner, and no longer credits a piped run (`pytest | tail` now blocks once at Stop). It also accepts `make test`, `rspec`, `phpunit`, `dotnet test`, `deno test`, `ctest`, `npm t` and the configured `project.test_cmd`.
- `dod-stop-gate.py`: a failed or denied edit no longer blocks Stop, code suffixes match case-insensitively with more languages (`.php .kts .vue .svelte .dart .lua .scala .ex`), and one pathological JSON line no longer disables the gate.
- `brief-contract-gate.py` (strict profile only): `scratchpad` must be a whole word and headings inside a closed code fence no longer satisfy the brief contract.
- `session-model.py` reads the claude argv through `KERN_PROCARGS2` on macOS, so a quoted `--model x` argument is not taken as the session model.
- The hook latency gate now times Bash and Edit dispatch with a 3x-baseline ceiling.
