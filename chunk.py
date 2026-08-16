import fitz

def extract_text(pdf_path):
    doc = fitz.open(pdf_path)
    all_text = ""
    for page in doc:
        all_text += page.get_text()
    doc.close()
    return all_text

def extract_pages(pdf_path):
    """Returns a list of(page_number, page_text) tuples intead of one blob"""
    doc = fitz.open(pdf_path)
    pages = []
    for page_num, page in enumerate(doc):
        pages.append((page_num + 1, page.get_text()))
    doc.close()
    return pages

def chunk_text(text, chunk_size=500, overlap = 50):
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        chunks.append(chunk)
        start += chunk_size - overlap # move forward, but re-include the overlap
    return chunks

def chunk_pages(pages, chunk_size = 500, overlap = 50):
    """chunks each page separately, returns list of (chunk_text, page_number) tuples."""
    tagged_chunks = []
    for page_num, page_text in pages:
        page_chunks = chunk_text(page_text, chunk_size, overlap)
        for chunk in page_chunks:
            tagged_chunks.append((chunk, page_num))
    return tagged_chunks

if __name__ == "__main__":
    pages = extract_pages("sample.pdf")
    tagged = chunk_pages(pages)
    print(f"Total tagged chunks: {len(tagged)}")
    print(f"First chunk: {tagged[0]}")
    print(f"Last chunk: {tagged[-1]}")

    """
    text = extract_text("sample.pdf")
    chunks = chunk_text(text)
    print(f"Total characters: {len(text)}")
    print(f"Total chunks: {len(chunks)}")
    print(f"\n---First chunk---")
    print(chunks[0])
    print(f"\n---Second chunk---")
    print(chunks[1]) 
    """