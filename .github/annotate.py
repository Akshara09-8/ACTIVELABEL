"""Turn the end of a failed test log into a GitHub error annotation.

Annotations are readable through GitHub's public API, so a failure in this public repo can be
diagnosed without signing in to read the full log.
"""

import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text(errors="replace") if path.exists() else "(no test output captured)"
tail = text[-6000:].replace("\r", "")
# keep the failure summary lines, which is what matters most
lines = [ln for ln in tail.splitlines() if ln.strip()]
body = "\n".join(lines[-120:])
escaped = body.replace("%", "%25").replace("\n", "%0A")
print(f"::error title=Test failure ({path.name})::{escaped}")
