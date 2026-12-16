"""Data only: heredoc ask-tier rows `(command, safe, unsafe)`.

"A" = allowed, "R" = refused, "R*" = refused with a reason starting `ASK_PREFIX`. In safe
mode a plain "R" means the allowlist refuses first; only the verdict is asserted there.
"""

ASK_ROWS = (
    ("bash <<< 'rm -rf x'", "R", "R*"),
    ("zsh <<'EOF'\nls\nEOF", "R", "R*"),
    ("/bin/bash <<'EOF'\nls\nEOF", "R", "R*"),
    ("FOO=1 bash <<'EOF'\nls\nEOF", "R", "R*"),
    ("env bash <<'EOF'\nls\nEOF", "R", "R*"),
    ("cat <<'EOF' | sh\nls\nEOF", "R", "R*"),
    ("cat <<'EOF' | env FOO=1 bash\nls\nEOF", "R", "R*"),
    ("cat <<'A' <<'B' | bash\na\nA\nb\nB", "R", "R*"),
    ("cat <<'EOF' > f | bash\nx\nEOF", "R", "R*"),
    ("node <<'JS'\nrequire('fs').rmSync('x')\nJS", "R*", "R*"),
    ("ruby <<'RB'\nFileUtils.rm_rf('x')\nRB", "R", "R*"),
    ("python3.12 - <<'PY'\nimport os\nos.unlink('x')\nPY", "R*", "R*"),
    ("python3 - <<-'PY'\n\timport os\n\tos.remove('x')\n\tPY", "R*", "R*"),
)

ALLOW_ROWS = (
    ("cat <<'EOF' > notes.txt\nhi\nEOF", "A", "A"),
    ("git commit -F - <<'EOF'\nfix: x\n\nbody mentions bash <<x and source /dev/stdin\nEOF",
     "A", "A"),
    ("python3 - <<'PY'\nprint(1)\nPY", "A", "A"),
    ("cat <<'EOF' | python3\nprint(1)\nEOF", "A", "A"),
    ("cat <<'EOF' | grep x\nx\nEOF", "A", "A"),
    ("cat <<'a|b' | grep x\nx\na|b", "A", "A"),
    ("ssh host <<'EOF'\nls\nEOF", "R", "A"),
    ("shellcheck <<'EOF'\nx\nEOF", "R", "A"),
    ("echo bash <<'EOF'\nx\nEOF", "A", "A"),
    ("grep -r source <<< x", "A", "A"),
    ("ls . <<< x", "A", "A"),
    ("cat <<'bash'\nx\nbash", "A", "A"),
    ('git commit -m "source x <<< y"', "A", "A"),
    ("git -C repo commit -F - <<'EOF'\nmsg\nEOF", "A", "A"),
    ("git commit -F - <<EOF\nfix: x\nEOF", "R", "A"),
)

DENY_OUTRANKS_ASK = "rm -rf / ; bash <<'EOF'\nls\nEOF"
ASK_ALONE = "bash <<'EOF'\nls\nEOF"
TIMING_INPUTS = ("bash " * 2000, "source x " * 2000, "bash <<" * 2000, "|" * 4000, "env " * 3000)
