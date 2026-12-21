#!/bin/bash
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
export HOME=$D/home PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$D/fresh/src
exec python3 -c 'import sys; from claudekit.cli.main import main; sys.exit(main())' "$@"
