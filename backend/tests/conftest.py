import os
import sys
from pathlib import Path

os.environ["PRICEFAIR_NO_AUTOCREATE"] = "1"  # don't create a real database file on import
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
