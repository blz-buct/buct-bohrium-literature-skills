import sys, pymupdf
from PIL import Image
pdf, out = sys.argv[1], sys.argv[2]; cols = int(sys.argv[3]) if len(sys.argv) > 3 else 3
d = pymupdf.open(pdf); ims = []
for pg in d:
    pix = pg.get_pixmap(dpi=55); ims.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
w, h = ims[0].size; rows = (len(ims) + cols - 1) // cols
sheet = Image.new("RGB", (cols * (w + 6), rows * (h + 6)), (120, 120, 120))
for i, im in enumerate(ims): sheet.paste(im, ((i % cols) * (w + 6), (i // cols) * (h + 6)))
sheet.save(out); print(len(ims), "pages ->", out, sheet.size)
