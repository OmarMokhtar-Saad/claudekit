#!/bin/sh
# Prints the claudekit PR-queue line for a Claude Code statusline. Always exits 0.
# CK_BIN overrides the `ck` binary (default: ck on PATH). Extra arguments go to `ck queue line`.
"${CK_BIN:-ck}" queue line "$@" 2>/dev/null || true
