import os
import requests
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer
from chunk import extract_pages, chunk_pages

load_dotenv()

QDRANT_URL = os.getenv("QDRANT_URL")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
COLLECTION_NAME = "omnibrain_docs"

HEADERS = {
    "api-key": QDRANT_API_KEY,
    "Content-Type": "application/json"
}

model = SentenceTransformer("all-MiniLM-L6-v2")


def create_collection():
    """Creates the collection (like a table) in Qdrant. Only needs to run once."""
    url = f"{QDRANT_URL}/collections/{COLLECTION_NAME}"
    payload = {
        "vectors": {
            "size": 384,          # matches all-MiniLM-L6-v2's output dimension
            "distance": "Cosine"  # same metric we've been using manually
        }
    }
    response = requests.put(url, headers=HEADERS, json=payload)
    print(f"Create collection: {response.status_code} - {response.json()}")


def upload_chunks(pdf_path="sample.pdf"):
    """Extracts, chunks, embeds, and uploads all chunks with page numbers as metadata."""
    pages = extract_pages(pdf_path)
    tagged_chunks = chunk_pages(pages)

    chunks = [chunk for chunk, page_num in tagged_chunks]
    page_numbers = [page_num for chunk, page_num in tagged_chunks]
    embeddings = model.encode(chunks)

    points = [
        {
            "id": i,
            "vector": embeddings[i].tolist(),
            "payload": {"text": chunks[i], "page": page_numbers[i]}
        }
        for i in range(len(chunks))
    ]

    url = f"{QDRANT_URL}/collections/{COLLECTION_NAME}/points"
    response = requests.put(url, headers=HEADERS, json={"points": points})
    print(f"Upload points: {response.status_code} - {response.json()}")


def search(query, top_k=3):
    """Same interface as store.py's search() - returns (text, score, page) tuples."""
    query_vector = model.encode(query).tolist()

    url = f"{QDRANT_URL}/collections/{COLLECTION_NAME}/points/search"
    payload = {
        "vector": query_vector,
        "limit": top_k,
        "with_payload": True
    }
    response = requests.post(url, headers=HEADERS, json=payload)
    results = response.json()["result"]

    return [(hit["payload"]["text"], hit["score"], hit["payload"]["page"]) for hit in results]


if __name__ == "__main__":
    print("Creating collection...")
    create_collection()

    print("\nUploading chunks...")
    upload_chunks()

    print("\nTesting search...")
    query = "What did United Airlines request from the SEC?"
    results = search(query)
    for text, score, page in results:
        print(f"\nScore: {score:.4f} | Page: {page}")
        print(text[:200])