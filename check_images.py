import fitz

doc = fitz.open("sample_charts.pdf")
print(f"Total pages: {len(doc)}")

for page_num, page in enumerate(doc):
    images = page.get_images(full=True)
    print(f"Page {page_num + 1}: {len(images)} images")

doc.close()