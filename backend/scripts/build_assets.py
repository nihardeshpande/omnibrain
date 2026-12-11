#!/usr/bin/env python
"""Build ingestion and citation assets from the source PDFs.

- copies each source PDF to ``backend/data/source/<document>.pdf``
- rasterizes SEC filing pages to ``backend/data/citations/sec-filing/page-N.png``
- copies/reuses chart page PNGs in ``backend/data/charts/page-N.png``
- writes ``backend/data/manifest.json``

Offline only; never imported by runtime code.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

SOURCES = (
    ("sample.pdf", "sec-filing", "citations"),
    ("sample_charts.pdf", "investor-deck", "charts"),
)


def rasterize(pdf_path: Path, out_dir: Path, dpi: int) -> int:
    import fitz

    out_dir.mkdir(parents=True, exist_ok=True)
    with fitz.open(pdf_path) as document:
        for index, page in enumerate(document):
            pixmap = page.get_pixmap(dpi=dpi)
            pixmap.save(str(out_dir / f"page-{index + 1}.png"))
        return len(document)


def build(root: Path, data_dir: Path, dpi: int) -> dict:
    source_dir = data_dir / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"documents": []}

    for filename, document, kind in SOURCES:
        pdf_path = root / filename
        if not pdf_path.exists():
            raise FileNotFoundError(f"Source PDF not found: {pdf_path}")

        target_pdf = source_dir / f"{document}.pdf"
        shutil.copy2(pdf_path, target_pdf)

        if kind == "charts":
            chart_dir = data_dir / "charts"
            chart_dir.mkdir(parents=True, exist_ok=True)
            existing = sorted(
                root.glob("page_*.png"),
                key=lambda path: int(path.stem.rsplit("_", 1)[-1]),
            )
            if existing:
                pages = []
                for image in existing:
                    number = int(image.stem.rsplit("_", 1)[-1])
                    target = chart_dir / f"page-{number}.png"
                    shutil.copy2(image, target)
                    pages.append(
                        {"page": number, "image_path": f"charts/{target.name}"}
                    )
            else:
                count = rasterize(pdf_path, chart_dir, dpi)
                pages = [
                    {"page": number, "image_path": f"charts/page-{number}.png"}
                    for number in range(1, count + 1)
                ]
            manifest["documents"].append(
                {
                    "document": document,
                    "source": f"source/{target_pdf.name}",
                    "pages": pages,
                }
            )
            continue

        out_dir = data_dir / "citations" / document
        count = rasterize(pdf_path, out_dir, dpi)
        manifest["documents"].append(
            {
                "document": document,
                "source": f"source/{target_pdf.name}",
                "pages": [
                    {
                        "page": number,
                        "image_path": f"citations/{document}/page-{number}.png",
                    }
                    for number in range(1, count + 1)
                ],
            }
        )

    manifest_path = data_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(REPO_ROOT), help="Directory with source PDFs.")
    parser.add_argument("--data-dir", default=str(BACKEND_DIR / "data"))
    parser.add_argument("--dpi", type=int, default=144)
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        args = parse_args()
        result = build(Path(args.root), Path(args.data_dir), args.dpi)
        total = sum(len(doc["pages"]) for doc in result["documents"])
        print(f"Built {total} page assets in {args.data_dir}.")
    except Exception as exc:  # noqa: BLE001 - operator-facing script
        print(f"Asset build failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
