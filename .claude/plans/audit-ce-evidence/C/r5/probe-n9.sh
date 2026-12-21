R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
export PYTHONDONTWRITEBYTECODE=1 HOME=$R/r5/home-n9 PYTHONPATH=$R/r3/p/src
S=$R/r3/p/.claude/operations/scripts
mkdir -p $HOME/.claude; cd $R/r5
echo '{"r":"python"}' > $HOME/.claude/fleet-private.json
echo "config: $(cat $HOME/.claude/fleet-private.json)  (HOME=$HOME)"
/usr/local/bin/python3 - <<EOF 2>&1 | tail -6
import sys; sys.path.insert(0, "$S")
import fleet_sync_config as c
print("loaded from", c.__file__)
print("STACKS['r'] =", repr(c.STACKS["r"]))
import fleet_sync_carry as k
print("carry_routing_lines on STACKS['r']:")
try:
    print(k.carry_routing_lines.__name__)
except Exception as e:
    print(type(e).__name__, e)
EOF
grep -n "def carry_routing_lines" -A3 $S/fleet_sync_carry.py | head -6
