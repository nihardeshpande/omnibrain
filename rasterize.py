import fitz

doc = fitz.open("sample_charts.pdf")

for page_num, page in enumerate(doc):
    # Render page at 2x resolution for better chart readability
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
    output_path = f"page_{page_num + 1}.png"
    pix.save(output_path)
    print(f"Saved {output_path}")

doc.close()