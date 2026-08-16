import fitz

doc = fitz.open("sample.pdf")

for page_num, page in enumerate(doc):
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
    output_path = f"sec_page_{page_num + 1}.png"
    pix.save(output_path)
    print(f"Saved {output_path}")

doc.close()