"""Test bootstrap: force offline (no network) and put the repo root on sys.path."""
import os
import sys
from pathlib import Path

os.environ["MEDMINDER_OFFLINE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
