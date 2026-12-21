#!/bin/bash
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D/fresh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D/fresh/src HOME=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D/home PYTHONUSERBASE=/Users/omarmokhtar/Library/Python/3.9
exec /usr/bin/python3 -m pytest -p no:cacheprovider "$@"
