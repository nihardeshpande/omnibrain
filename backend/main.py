"""Entry point for the OmniBrain backend.

Thin wrapper that creates the FastAPI app via create_app().
This preserves the old import pattern (from agent_graph import app)
as a compatibility shim during the Phase 1 transition.
"""
import os

# Set up path so `omnibrain` package is importable
import sys
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from omnibrain.api.app import create_app

# Create the FastAPI app instance
app = create_app()

# Keep backward compatibility: `api` object for Vercel's FastAPI preset
# that looks for an `app` object in main.py
api = app

# Note: The old `from agent_graph import app` import is preserved as a
# compatibility shim. The shim is removed in Phase 2 when the new
# graph-based handler is fully in place.