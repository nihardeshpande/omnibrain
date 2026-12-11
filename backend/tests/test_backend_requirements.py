from pathlib import Path

RUNTIME_REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"

FORBIDDEN = {
    "torch",
    "sentence-transformers",
    "pymupdf",
    "fitz",
    "yfinance",
    "qdrant-client",
}


def test_runtime_manifest_is_slim():
    lines = RUNTIME_REQUIREMENTS.read_text(encoding="utf-8").splitlines()
    packages = {
        line.split("==")[0].split(">=")[0].split("<")[0].strip().lower()
        for line in lines
        if line.strip() and not line.strip().startswith("#")
    }
    assert packages.isdisjoint(FORBIDDEN)
