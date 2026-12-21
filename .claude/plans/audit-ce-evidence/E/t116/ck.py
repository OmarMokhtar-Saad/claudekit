import sys
from claudekit.cli.main import main
import claudekit; sys.stderr.write("[claudekit=%s]\n" % claudekit.__file__) if "--proof" in sys.argv else None
sys.argv = [a for a in sys.argv if a != "--proof"]
sys.exit(main())
