import fitz

def extract_text(pdf_path):
    doc = fitz.open(pdf_path)
    all_text = ""
    for page in doc:
        all_text += page.get_text()
    doc.close()
    return all_text

def chunk_text(text, chunk_size=500, overlap = 50):
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        chunks.append(chunk)
        start += chunk_size - overlap # move forward, but re-include the overlap
    return chunks

if __name__ == "__main__":
    text = extract_text("sample.pdf")
    chunks = chunk_text(text)

    print(f"Total characters: {len(text)}")
    print(f"Total chunks: {len(chunks)}")
    print(f"\n---First chunk---")
    print(chunks[0])
    print(f"\n---Second chunk---")
    print(chunks[1])