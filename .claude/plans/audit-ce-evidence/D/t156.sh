#!/bin/bash
# #156 src-no-test matrix. All inside $R/s156 (own git repo).
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
S=$R/fresh/.claude/operations/scripts
export HOME=$R/home GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
rm -rf $R/s156; mkdir -p $R/s156; cd $R/s156
git init -q -b main; git config user.email a@b; git config user.name t
echo base > README.md; git add -A; git commit -qm base
run() { # label; creates branch from main, applies $2 shell, commits, runs script
  local label=$1; shift
  git checkout -q main; git branch -q -D t 2>/dev/null; git checkout -q -b t
  eval "$1"; git add -A; git commit -qm c 2>/dev/null
  out=$(python3 $S/src-no-test.py 2>&1); echo "[$label] rc=$? :: ${out:-<silent>}" | cut -c1-230
}
run src_only 'mkdir -p src; echo x > src/a.py'
run src_plus_test 'mkdir -p src tests; echo x > src/a.py; echo x > tests/test_a.py'
run test_only 'mkdir -p tests; echo x > tests/test_a.py'
run docs_only 'echo x > docs.md'
run unicode_name 'mkdir -p src; echo x > "src/caf\xc3\xa9.py"; echo x > src/b.txt'
run space_name 'mkdir -p src; echo x > "src/my mod.py"'
run src_in_Test_dir 'mkdir -p src/Tests; echo x > src/Tests/real_prod.py'
run helper_only_tests 'mkdir -p src tests/helpers; echo x > src/a.py; echo x > tests/helpers/util.py'
run conftest_only 'mkdir -p src tests; echo x > src/a.py; echo x > tests/conftest.py'
run init_only_in_tests 'mkdir -p src tests; echo x > src/a.py; echo x > tests/__init__.py'
run vendor_test 'mkdir -p src vendor/tests; echo x > src/a.py; echo x > vendor/tests/test_v.py'
run delete_src 'git rm -q README.md; echo x > a.py; git add -A; git commit -qm k; git rm -q a.py'
run rename_src 'echo x > m.py; git add -A; git commit -qm k; git checkout -q main; git checkout -q -b t2; git checkout -q t; git mv m.py n.py'
run ts_spec 'mkdir -p src; echo x > src/a.ts; echo x > src/a.spec.ts'
run go_test 'echo x > a.go; echo x > a_test.go'
run swift_src 'echo x > a.swift; echo x > b.php; echo x > c.c'
run many_src 'for i in 1 2 3 4 5; do echo x > f$i.py; done'
run src_plus_deleted_test 'echo x > a.py; git rm -q README.md'
echo "-- no main branch, no upstream"; git checkout -q -b other; git branch -q -D main t 2>/dev/null; python3 $S/src-no-test.py; echo rc=$?
echo "-- not a repo"; (cd $R && python3 $S/src-no-test.py; echo rc=$?)
echo "-- bad range"; python3 $S/src-no-test.py --range nope..nada; echo rc=$?
