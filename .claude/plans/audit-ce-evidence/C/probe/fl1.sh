#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
SRC=${1:-$R/src}
W=$R/work-fl; rm -rf $W; mkdir -p $W; cd $W
FT="python3 $SRC/.claude/operations/scripts/flake_triage.py"
# fake runner: pass/fail pattern from $PAT, counter in file
cat > $W/fake.sh <<'EOS'
#!/bin/bash
n=$(cat $FAKE_N 2>/dev/null || echo 0); n=$((n+1)); echo $n > $FAKE_N
c=${FAKE_PAT:0:1}; FAKE_PAT=${FAKE_PAT:1}
ch=$(echo "$FAKE_PAT_ALL" | cut -c$n)
if [ "$ch" = "P" ]; then echo "1 passed in 0.01s"; exit 0; else echo "FAILED t.py::test_x - assert 0"; echo "1 failed in 0.01s"; exit 1; fi
EOS
chmod +x $W/fake.sh
run(){ echo "\$ ft $*"; "$@"; echo "rc=$?"; }
export FAKE_N=$W/n
echo "--- mix P F P"; rm -f $FAKE_N; FAKE_PAT_ALL=PFP run $FT triage --cmd "$W/fake.sh" --test t.py::test_x
echo "--- all F"; rm -f $FAKE_N; FAKE_PAT_ALL=FFF run $FT triage --cmd "$W/fake.sh" --test t.py::test_x
echo "--- all P"; rm -f $FAKE_N; FAKE_PAT_ALL=PPP run $FT triage --cmd "$W/fake.sh" --test t.py::test_x
echo "--- runs 1"; run $FT triage --cmd "$W/fake.sh" --test t.py::test_x --runs 1
echo "--- runs 0 / -3"; run $FT triage --cmd "$W/fake.sh" --test t.py::test_x --runs 0
echo "--- bad cmd"; run $FT triage --cmd "" --test x
echo "--- missing binary"; run $FT triage --cmd "/nonexistent/bin" --test x
echo "--- unbalanced quote"; run $FT triage --cmd "foo 'bar" --test x
echo "--- test id dash"; run $FT triage --cmd "$W/fake.sh" --test -x
echo "--- test id newline"; run $FT triage --cmd "$W/fake.sh" --test "$(printf 'a\nb')"
echo "--- timeout"; run $FT triage --cmd "sleep 5" --test x --timeout 0.3 --runs 2
echo "--- quarantine add flake"
export FAKE_N=$W/n; rm -f $FAKE_N; FAKE_PAT_ALL=PFP run $FT quarantine add --cmd "$W/fake.sh" --test t.py::test_x --owner me --ticket https://x.example/1 --store $W/q.jsonl
cat $W/q.jsonl
echo "--- quarantine add w/o trailing newline then add again"
printf '%s' "$(cat $W/q.jsonl)" > $W/q2.jsonl
rm -f $FAKE_N; FAKE_PAT_ALL=PFP run $FT quarantine add --cmd "$W/fake.sh" --test t.py::test_y --owner me --ticket https://x.example/2 --store $W/q2.jsonl
cat $W/q2.jsonl
run $FT quarantine list --store $W/q2.jsonl
echo "--- list expired / future"
printf '%s\n' '{"test":"a","owner":"o","ticket":"https://t/1","date":"2020-01-01","verdict":"flake","runs":[]}' '{"test":"b","owner":"o","ticket":"https://t/1","date":"2999-01-01","verdict":"flake","runs":[]}' > $W/q3.jsonl
run $FT quarantine list --store $W/q3.jsonl
run $FT quarantine list --store $W/q3.jsonl --today 2999-06-01
run $FT quarantine list --store $W/q3.jsonl --today notadate
echo "--- all pass no failure-log"
rm -f $FAKE_N; FAKE_PAT_ALL=PPP run $FT quarantine add --cmd "$W/fake.sh" --test t.py::test_x --owner me --ticket https://x.example/1 --store $W/q4.jsonl
echo "--- all pass + hand-supplied fake failure log"
printf 'FAILED t.py::test_x\n1 failed in 0.1s\n' > $W/fail.log
rm -f $FAKE_N; FAKE_PAT_ALL=PPP run $FT quarantine add --cmd "$W/fake.sh" --test t.py::test_x --owner me --ticket https://x.example/1 --store $W/q4.jsonl --failure-log $W/fail.log
cat $W/q4.jsonl
echo "--- bad ticket"
run $FT quarantine add --cmd "$W/fake.sh" --test t --owner me --ticket http://x --store $W/q5.jsonl
run $FT quarantine add --cmd "$W/fake.sh" --test t --owner me --ticket "https://" --store $W/q5.jsonl
run $FT quarantine add --cmd "$W/fake.sh" --test t --owner me --ticket "https://a b/ c" --store $W/q5.jsonl
