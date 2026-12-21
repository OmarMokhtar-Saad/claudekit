#!/bin/bash
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
cd $D/r3; rm -rf ap; mkdir ap
CK=$D/ckf.sh
mk() { rm -rf ap/$1; mkdir -p ap/$1; cp -R $D/pf/. ap/$1/; printf '{"name":"x","scripts":{"test":"jest","build":"tsc","lint":"eslint ."}}\n' > ap/$1/package.json; : > ap/$1/package-lock.json; }
run() { local l=$1; shift; echo "=== $l"; ( cd $D/r3/ap/$1 2>/dev/null; true ); $CK "$@" 2>&1 | tail -${N:-6}; echo "rc=${PIPESTATUS[0]}"; }
snap() { (cd ap/$1 && find . -type f -not -path './.git/*' | sort | xargs shasum 2>/dev/null | shasum | cut -c1-12); }
ls -a pf | head -12
mk base
echo "--- A adapt (live) on package.json project"; $CK adapt ap/base 2>&1 | tail -8; echo rc=$?
echo "snapA=$(snap base)"
echo "--- A2 second adapt -> idempotent?"; $CK adapt ap/base 2>&1 | tail -4; echo "snapA2=$(snap base)"
echo "--- B git status-ish: what files changed vs pf"; diff -rq $D/pf ap/base 2>/dev/null | head
echo "--- C CRLF CLAUDE.project.md"
mk crlf; f=ap/crlf/.claude/local/CLAUDE.project.md; ls -la $f; head -c 300 $f | od -c | head -3
