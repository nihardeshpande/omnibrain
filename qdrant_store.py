import os
from pathlib import Path
import requests
from dotenv import load_dotenv
from chunk import extract_pages, chunk_pages

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

QDRANT_URL = os.getenv("QDRANT_URL")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
COLLECTION_NAME = "omnibrain_docs"

HEADERS = {
    "api-key": QDRANT_API_KEY,
    "Content-Type": "application/json"
}
VECTOR_SIZE = 384

model = None


def get_model():
    """Load the embedding model on first search, not during API startup."""
    global model
    if model is None:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer("all-MiniLM-L6-v2")
    return model


def create_collection():
    """Ensure the collection exists without deleting existing data."""
    if not QDRANT_URL or not QDRANT_API_KEY:
        raise RuntimeError("Set QDRANT_URL and QDRANT_API_KEY in .env first.")
    url = f"{QDRANT_URL.rstrip('/')}/collections/{COLLECTION_NAME}"
    existing = requests.get(url, headers=HEADERS, timeout=20)
    if existing.ok:
        collection = existing.json().get("result", {})
        vectors = collection.get("config", {}).get("params", {}).get("vectors", {})
        if isinstance(vectors, dict) and vectors.get("size") != VECTOR_SIZE:
            raise RuntimeError(
                f"Collection {COLLECTION_NAME} has incompatible vector config: {vectors}"
            )
        print(f"Collection {COLLECTION_NAME} already exists; keeping its data.")
        return
    if existing.status_code != 404:
        existing.raise_for_status()

    payload = {
        "vectors": {
            "size": VECTOR_SIZE,
            "distance": "Cosine"
        }
    }
    response = requests.put(url, headers=HEADERS, json=payload, timeout=30)
    response.raise_for_status()
    print(f"Created collection {COLLECTION_NAME}.")


def upload_chunks(pdf_path=ROOT / "sample.pdf"):
    """Extracts, chunks, embeds, and uploads all chunks with page numbers as metadata."""
    pages = extract_pages(str(pdf_path))
    tagged_chunks = chunk_pages(pages)

    chunks = [chunk for chunk, page_num in tagged_chunks]
    page_numbers = [page_num for chunk, page_num in tagged_chunks]
    embeddings = get_model().encode(chunks)

    points = [
        {
            "id": i,
            "vector": embeddings[i].tolist(),
            "payload": {"text": chunks[i], "page": page_numbers[i]}
        }
        for i in range(len(chunks))
    ]

    url = f"{QDRANT_URL.rstrip('/')}/collections/{COLLECTION_NAME}/points?wait=true"
    for start in range(0, len(points), 64):
        response = requests.put(
            url, headers=HEADERS, json={"points": points[start:start + 64]}, timeout=60
        )
        response.raise_for_status()
    print(f"Uploaded {len(points)} chunks to {COLLECTION_NAME}.")


def search(query, top_k=3):
    """Same interface as store.py's search() - returns (text, score, page) tuples."""
    query_vector = get_model().encode(query).tolist()

    url = f"{QDRANT_URL.rstrip('/')}/collections/{COLLECTION_NAME}/points/search"
    payload = {
        "vector": query_vector,
        "limit": top_k,
        "with_payload": True
    }
    response = requests.post(url, headers=HEADERS, json=payload, timeout=30)
    response.raise_for_status()
    results = response.json()["result"]

    return [(hit["payload"]["text"], hit["score"], hit["payload"]["page"]) for hit in results]


if __name__ == "__main__":
    print("Checking Qdrant collection...")
    create_collection()

    print("\nUploading chunks...")
    upload_chunks()

    print("\nTesting search...")
    query = "What did United Airlines request from the SEC?"
    results = search(query)
    for text, score, page in results:
        print(f"\nScore: {score:.4f} | Page: {page}")
        print(text[:200])
