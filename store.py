import numpy as np
from sentence_transformers import SentenceTransformer
from chunk import extract_pages, chunk_pages

model = SentenceTransformer("all-MiniLM-L6-v2")

pages = extract_pages("sample.pdf")
tagged_chunks = chunk_pages(pages)  # list of (chunk_text, page_num)

chunks = [chunk for chunk, page_num in tagged_chunks]
page_numbers = [page_num for chunk, page_num in tagged_chunks]

embeddings = model.encode(chunks)

def cosine_similarity(query_vec, doc_vecs):
    query_norm = query_vec / np.linalg.norm(query_vec)
    doc_norms = doc_vecs / np.linalg.norm(doc_vecs, axis=1, keepdims=True)
    return doc_norms @ query_norm

def search(query, top_k=3):
    query_vec = model.encode(query)
    scores = cosine_similarity(query_vec, embeddings)
    top_indices = np.argsort(scores)[::-1][:top_k]
    return [(chunks[i], scores[i], page_numbers[i]) for i in top_indices]

if __name__ == "__main__":
    query = "What did United Airlines request from the SEC?"
    results = search(query)

    print(f"--- Top 3 results for: '{query}' ---")
    for text_chunk, score, page_num in results:
        print(f"\nScore: {score:.4f} | Page: {page_num}")
        print(text_chunk[:200])