#!/bin/bash
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
cd $D/clone
stored=$(/usr/bin/python3 -c "
import json;print(json.load(open('evals/cassettes/verifier-ground-truth.json'))['prompt_surface']['operations_scripts'])")
echo "stored operations_scripts digest: $stored"
for c in 031c72b9 c512f79e 35619534 510331b2; do
  W=$D/r3/bis-$c; rm -rf $W; mkdir -p $W
  git archive $c .claude/operations/scripts | tar -x -C $W
  d=$(PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -c "
import sys; sys.path.insert(0,'$D/fresh/scripts')
import evalcassette as ec; print(ec._digest_tree('$W/.claude/operations/scripts'))")
  echo "$c digest=$d match=$([ "$d" = "$stored" ] && echo YES || echo no)"
done
