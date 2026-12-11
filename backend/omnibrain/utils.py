"""Utility functions for OmniBrain backend (safety baseline, Phase 0/1).

Shared helpers used across the package without creating circular imports.
"""
from __future__ import annotations


def sse(payload: dict) -> str:
    """Format a dictionary as a Server-Sent Event data packet."""
    import json
    return f"data: {json.dumps(payload)}\n\n"