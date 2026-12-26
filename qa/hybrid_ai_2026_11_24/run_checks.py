"""Reuse secret-redacted capture while isolating all new evidence destinations."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from qa.image_policy_finalization_2026_11_22 import run_checks as capture  # noqa: E402

capture.EVIDENCE = Path(__file__).resolve().parent / "evidence"


if __name__ == "__main__":
    capture.main()
