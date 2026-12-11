import os
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures"
sys.path.insert(0, str(TESTS.parent / "scripts"))
sys.path.insert(0, str(TESTS))

import lc_common  # noqa: E402,F401  (registers the private venv of the real LITCHECK_HOME first)

# Offline tests must not touch the user's cache/config: isolate unless running live tests.
if not os.environ.get("LITCHECK_LIVE"):
    os.environ["LITCHECK_HOME"] = tempfile.mkdtemp(prefix="litcheck_test_home_")


def body(*paras):
    return [{"text": t, "loc": f"para {i + 1}"} for i, t in enumerate(paras)]
