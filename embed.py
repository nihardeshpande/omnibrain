from sentence_transformers import SentenceTransformer
from chunk import extract_text, chunk_text

# This downloads a small pretrained model the first time you run it (~80MB)
model = SentenceTransformer("all-MiniLM-L6-v2")

text = extract_text("sample.pdf")
chunks = chunk_text(text)

# Turn every chunk into a vector in one batch call
embeddings = model.encode(chunks)

print(f"Number of chunks: {len(chunks)}")
print(f"Shape of embeddings: {embeddings.shape}")
print(f"First embedding (first 10 numbers): {embeddings[0][:10]}")