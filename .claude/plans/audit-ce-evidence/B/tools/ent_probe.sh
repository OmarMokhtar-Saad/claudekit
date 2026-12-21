#!/usr/bin/env bash
# usage: ent_probe.sh  (uses tools/envf.sh = fresh tree). Probes scan-entropy via the real CLI.
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B
. $R/tools/envf.sh
export LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8
D=$R/ent; rm -rf $D; mkdir -p $D; cd $D
python3 -c "import claudekit;print('claudekit.__file__=',claudekit.__file__)"
KEY='Zk9xQ2mV7bT4pL8wR3nY6dH1sJ5c'   # 28 chars, mixed
mkdiff() { # path content -> unified diff with 1 added line
  printf 'diff --git a/%s b/%s\n--- /dev/null\n+++ b/%s\n@@ -0,0 +1 @@\n+%s\n' "$1" "$1" "$1" "$2"
}
run() { # label ; reads diff on stdin
  out=$(python3 -m claudekit.security scan-entropy --root "$D" 2>&1); rc=$?
  echo "[$1] rc=$rc out=[$(printf '%s' "$out" | head -3 | tr '\n' '|' | cut -c1-200)]"
}
mkdiff a.py "api_key = \"$KEY\"" | run baseline-detect
mkdiff a.py "api_key = \"$KEY\"  # ck-allow-entropy" | run inline-allow
printf 'a.py\n' > .entropy-allow
mkdiff a.py "api_key = \"$KEY\"" | run entropy-allow-exact
printf '*.py\n' > .entropy-allow
mkdiff src/deep/a.py "api_key = \"$KEY\"" | run entropy-allow-glob-star-crosses-dir
printf 'src/\n' > .entropy-allow
mkdiff src/a.py "api_key = \"$KEY\"" | run entropy-allow-dir-prefix-semantics
printf 'a.py:rule:3\n' > .gitleaksignore; rm .entropy-allow
mkdiff a.py "api_key = \"$KEY\"" | run gitleaksignore-path-rule-line
printf 'deadbeefdeadbeef:a.py:generic:3\n' > .gitleaksignore
mkdiff a.py "api_key = \"$KEY\"" | run gitleaksignore-commit-form-fingerprint
rm -f .gitleaksignore
# long line (>2000) with secret
LONG=$(python3 -c "print('{\"x\":\"'+'a'*2100+'\",\"apiKey\":\"$KEY\"}')")
mkdiff a.json "$LONG" | run long-line-2100-skipped
MIN=$(python3 -c "print('{\"apiKey\":\"$KEY\"}')")
mkdiff a.json "$MIN" | run json-short-line-detect
# special chars in password
mkdiff a.py 'password = "Xk9$mQ2vB7!tL4pR8wY3nH1"' | run password-with-specials
mkdiff a.py 'password = "Xk9mQ2vB7tL4pR8wY3nH1sJ5cZ"' | run password-alnum-detect
# value > 256
BIG=$(python3 -c "import random;random.seed(1);print(''.join(random.choice('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789') for _ in range(300)))")
mkdiff a.py "token = \"$BIG\"" | run value-300-chars
# alpha only key
mkdiff a.py 'secret = "QwErTyUiOpAsDfGhJkLzXcVbNmQwErTy"' | run alpha-only-key
# unicode / huge
mkdiff a.py "api_key = \"$KEY\" # é€ 日本" | run unicode-line
# non-utf8 bytes elsewhere in the diff (latin-1) + real secret in other file
{ mkdiff latin.txt "caf$(printf '\351')"; mkdiff b.py "api_key = \"$KEY\""; } | run latin1-byte-then-secret
{ mkdiff b.py "api_key = \"$KEY\""; mkdiff latin.txt "caf$(printf '\351')"; } | run secret-then-latin1-byte
LC_ALL=C LANG=C python3 -m claudekit.security scan-entropy --root $D < <({ mkdiff latin.txt "caf$(printf '\351')"; mkdiff b.py "api_key = \"$KEY\""; }) | head -2 | sed 's/^/[latin1 under LC_ALL=C] /'
# huge diff (many lines)
python3 - "$KEY" > $D/huge.diff <<'PY'
import sys
k=sys.argv[1]
print("diff --git a/h.py b/h.py\n--- /dev/null\n+++ b/h.py\n@@ -0,0 +1,50000 @@")
for i in range(50000): print("+api_key_%d = \"%s%d\"" % (i,k,i))
PY
s=$(date +%s); out=$(python3 -m claudekit.security scan-entropy --root "$D" < huge.diff); echo "[huge 50000 findings] rc=$? lines=$(printf '%s\n' "$out" | wc -l) last=[$(printf '%s\n' "$out" | tail -1)] secs=$(( $(date +%s)-s ))"
# adversarial: many keyword repeats on one line (<2000)
python3 -c "print('+++ b/x\n@@ -0 +1 @@\n+'+'token='*300)" | { printf 'diff --git a/x b/x\n'; cat; } > adv.diff
s=$(date +%s); python3 -m claudekit.security scan-entropy --root "$D" < adv.diff; echo "[adversarial token= x300] rc=$? secs=$(( $(date +%s)-s ))"
# path with control chars / newline
printf 'diff --git a/p b/p\n--- /dev/null\n+++ b/we\033[31mird.py\n@@ -0,0 +1 @@\n+api_key = "%s"\n' "$KEY" | run ctrl-char-path
# quoted unicode path
printf 'diff --git "a/\\303\\251.py" "b/\\303\\251.py"\n--- /dev/null\n+++ "b/\\303\\251.py"\n@@ -0,0 +1 @@\n+api_key = "%s"\n' "$KEY" | run quoted-unicode-path
# empty / garbage stdin
printf '' | run empty-stdin
printf 'not a diff\n' | run garbage-stdin
# CLI --root missing arg
mkdiff a.py "api_key = \"$KEY\"" | python3 -m claudekit.security scan-entropy --root; echo "[--root no value] rc=$?"
# secret not printed
mkdiff a.py "api_key = \"$KEY\"" | python3 -m claudekit.security scan-entropy | grep -c "$KEY" | sed 's/^/[secret echoed count] /'
# pre-commit hook: never blocks
echo "(pre-commit advisory checked separately)"
