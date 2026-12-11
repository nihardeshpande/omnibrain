"""Backend test bootstrap: make ``omnibrain`` importable and set safe env."""
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    # Append (not insert) so the legacy root `main.py` tests still win `import main`.
    sys.path.append(str(BACKEND_DIR))

os.environ.setdefault("GOOGLE_API_KEY", "test-key")
os.environ.setdefault("QDRANT_URL", "https://example.invalid")
os.environ.setdefault("QDRANT_API_KEY", "test-key")
os.environ.setdefault("APP_ENV", "development")
