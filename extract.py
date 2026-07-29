import fitz

doc = fitz.open("sample.pdf")
print(f"Total pages: {len(doc)}")

all_text = ""
total_images = 0

for page_num, page in enumerate(doc):
    text = page.get_text()
    images = page.get_images(full=True)
    
    all_text += text
    total_images += len(images)
    
    print(f"Page {page_num + 1}: {len(text)} chars, {len(images)} images")

print(f"\nTotal text length: {len(all_text)} characters")
print(f"Total images across document: {total_images}")

doc.close()