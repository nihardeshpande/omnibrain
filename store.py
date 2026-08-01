import numpy as np
from sentence_transformers import SentenceTransformer
from chunk import extract_text, chunk_text

model = SentenceTransformer("all-MiniLM-L6-v2")

text = extract_text("sample.pdf")
chunks = chunk_text(text)
embeddings = model.encode(chunks)  # shape: (num_chunks, 384)

def cosine_similarity(query_vec, doc_vecs):
    # Normalize each vector to unit length, then dot product = cosine similarity
    query_norm = query_vec / np.linalg.norm(query_vec)
    doc_norms = doc_vecs / np.linalg.norm(doc_vecs, axis=1, keepdims=True)
    return doc_norms @ query_norm  # matrix-vector multiply -> similarity score per doc

def search(query, top_k=3):
    query_vec = model.encode(query)
    scores = cosine_similarity(query_vec, embeddings)
    top_indices = np.argsort(scores)[::-1][:top_k]  # sort descending, take top_k
    return [(chunks[i], scores[i]) for i in top_indices]

if __name__ == "__main__":
    query = "What did United Airlines request from the SEC?"
    results = search(query)

    print(f"--- Top 3 results for: '{query}' ---")
    for text_chunk, score in results:
        print(f"\nScore: {score:.4f}")
        print(text_chunk[:200])