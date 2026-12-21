. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
export LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8 HOME=$S/home
D=$S/w/ent; rm -rf $D; mkdir -p $D; cd $D
$PY -c "import claudekit;print('claudekit.__file__=',claudekit.__file__)"
KEY='Zk9xQ2mV7bT4pL8wR3nY6dH1sJ5c'
mkdiff() { printf 'diff --git a/%s b/%s\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1 @@\n+%s\n' "$1" "$1" "$1" "$2"; }
run() { out=$($PY -m claudekit.security scan-entropy --root "$D" 2>&1); rc=$?; echo "[$1] rc=$rc out=[$(printf '%s' "$out" | head -3 | tr '\n' '|' | cut -c1-200)]"; }
mkdiff b.py "api_key = \"$KEY\"" | run secret-only
{ mkdiff latin.txt "caf$(printf '\351')"; mkdiff b.py "api_key = \"$KEY\""; } | run latin1-then-secret
{ mkdiff b.py "api_key = \"$KEY\""; mkdiff latin.txt "caf$(printf '\351')"; } | run secret-then-latin1
