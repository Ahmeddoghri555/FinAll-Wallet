import sys
from pathlib import Path

FINANCIAL_INTELLIGENCE_PATH = str(Path(__file__).resolve().parent)
if FINANCIAL_INTELLIGENCE_PATH not in sys.path:
    sys.path.insert(0, FINANCIAL_INTELLIGENCE_PATH)
