### Changed
- `dod-stop-gate.py` is now declared in the profile system (`profiles.GUARDED_HOOKS`, `minimal` = `off`); its guard uses the exact `ECC_HOOK_PROFILE == "minimal"` form, so non-canonical spellings such as `Minimal` no longer turn it off.
