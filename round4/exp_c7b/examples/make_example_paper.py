#!/usr/bin/env python3
"""Regenerates the FICTIONAL example paper used by the minimal example (all names, numbers and results are invented; it is not a real study
and not an organiser case). Needs pymupdf.   usage: python3 make_example_paper.py example-paper.pdf"""
import sys
import pymupdf

out = sys.argv[1] if len(sys.argv) > 1 else "example-paper.pdf"
doc = pymupdf.open()
H, HB = "helv", "hebo"


def page():
    return doc.new_page(width=595, height=842)


def tb(pg, rect, text, size=10.5, font=H, align=0):
    r = pg.insert_textbox(pymupdf.Rect(rect[0], rect[1], rect[2], rect[3] + 20), text, fontsize=size, fontname=font, align=align, lineheight=1.35)
    assert r >= 0, text[:30]


p1 = page()
tb(p1, (50, 48, 545, 100), "Few-shot landslide identification from terrain and rainfall features: a fictional example study", 16, HB, 1)
tb(p1, (50, 104, 545, 124), "A. Example and B. Placeholder (fictional authors, Example University)", 9.5, H, 1)
tb(p1, (50, 140, 545, 160), "Abstract", 12, HB)
tb(p1, (50, 160, 545, 300), "Early landslide identification must work with few labelled samples. We propose a shallow machine-learning pipeline that fuses optical imagery, slope and seven-day accumulated rainfall, and test it on an invented mountain catchment. With 120 labelled samples the fused model reaches an overall accuracy of 91.2%, 6.5 percentage points above an optical-only baseline. The model was trained on a single catchment and its accuracy falls to 76% where vegetation cover is below 15%.", 10.5)
tb(p1, (50, 320, 545, 340), "1 Introduction", 12, HB)
tb(p1, (50, 342, 545, 470), "Landslides cause growing losses in mountain regions and early identification is a precondition for mitigation. Most published pipelines depend on thousands of hand labels. We ask a narrow question: when only 120 samples are available, does adding slope and rainfall to optical imagery give a usable detector? Our contributions are a feature-fusion pipeline and an honest analysis of where it fails.", 10.5)
p2 = page()
tb(p2, (50, 48, 545, 68), "2 Data and methods", 12, HB)
tb(p2, (50, 70, 545, 190), "The invented study area covers 312 km2. Optical imagery has 10 m resolution, slope is derived from a 30 m elevation model and rainfall is the accumulated total of the previous 7 days in mm. There are 120 labelled samples, 48 landslide and 72 non-landslide, split 70% for training and 30% for testing. The classifier is a random forest with 200 trees.", 10.5)
sh = p2.new_shape()
for x in (60, 190, 320):
    sh.draw_rect(pymupdf.Rect(x, 215, x + 100, 250))
sh.draw_rect(pymupdf.Rect(190, 290, 330, 325)); sh.draw_rect(pymupdf.Rect(400, 290, 520, 325))
for x in (110, 240, 370):
    sh.draw_line((x, 250), (260 if x < 300 else 300, 290))
sh.draw_line((330, 307), (400, 307)); sh.finish(color=(0, 0, 0), width=1); sh.commit()
for x, lab in ((60, "Optical"), (190, "Slope"), (320, "Rainfall 7 d")):
    tb(p2, (x + 2, 224, x + 98, 246), lab, 10, H, 1)
tb(p2, (192, 298, 328, 322), "Feature fusion", 10, H, 1); tb(p2, (402, 298, 518, 322), "Random forest", 10, H, 1)
tb(p2, (50, 340, 545, 372), "Figure 1. Pipeline schematic: three input features are fused and passed to a random-forest classifier.", 9.5, H, 1)
tb(p2, (50, 395, 545, 415), "3 Results", 12, HB)
tb(p2, (50, 417, 545, 520), "Figure 2 compares overall accuracy on the test set. The fused model reaches 91.2%, the optical-only baseline 84.7% and the slope-only baseline 79.3%. Table 1 lists recall: the fused model recovers 88% of landslides against 81% for the optical baseline.", 10.5)
sh = p2.new_shape(); base = 700
for x, h, c in ((100, 91.2, (0.2, 0.4, 0.8)), (210, 84.7, (0.6, 0.6, 0.6)), (320, 79.3, (0.6, 0.6, 0.6))):
    sh.draw_rect(pymupdf.Rect(x, base - h * 1.4, x + 60, base)); sh.finish(color=(0, 0, 0), fill=c, width=0.8)
sh.draw_line((80, base), (420, base)); sh.draw_line((80, base), (80, base - 150)); sh.finish(color=(0, 0, 0), width=1); sh.commit()
for x, lab, v in ((100, "Fused", "91.2"), (210, "Optical", "84.7"), (320, "Slope", "79.3")):
    tb(p2, (x - 5, base + 4, x + 65, base + 22), lab, 9.5, H, 1); tb(p2, (x - 5, base - float(v) * 1.4 - 18, x + 65, base - float(v) * 1.4 - 2), v, 9, H, 1)
tb(p2, (50, 735, 545, 765), "Figure 2. Overall accuracy (%) of the three models on the test set.", 9.5, H, 1)
p3 = page()
tb(p3, (50, 48, 545, 68), "Table 1. Accuracy and recall of each model on the test set.", 10, HB, 1)
rows = [["Model", "Accuracy / %", "Recall / %"], ["Fused", "91.2", "88"], ["Optical only", "84.7", "81"], ["Slope only", "79.3", "72"]]
sh = p3.new_shape()
for i in range(len(rows) + 1):
    sh.draw_line((120, 80 + i * 24), (475, 80 + i * 24))
sh.finish(color=(0, 0, 0), width=0.8); sh.commit()
for i, r in enumerate(rows):
    for j, c in enumerate(r):
        tb(p3, (125 + j * 120, 84 + i * 24, 240 + j * 120, 104 + i * 24), c, 10, H, 1)
tb(p3, (50, 210, 545, 230), "4 Discussion", 12, HB)
tb(p3, (50, 232, 545, 350), "Adding slope and rainfall improves identification, so terrain and trigger information are complementary. However, the model was trained on a single catchment and accuracy drops to 76% where vegetation cover is below 15%, probably because optical features separate poorly on bare ground. This limitation means the result cannot be transferred to other catchments without testing.", 10.5)
tb(p3, (50, 365, 545, 385), "5 Conclusion", 12, HB)
tb(p3, (50, 387, 545, 460), "The fusion pipeline reaches 91.2% accuracy with 120 labelled samples, 6.5 percentage points above the optical baseline. Next steps are tests on more catchments and a vegetation index.", 10.5)
tb(p3, (50, 480, 545, 500), "References", 12, HB)
tb(p3, (50, 502, 545, 560), "[1] Example A. A fictional review of landslide mapping. Journal of Examples 12(3), 2020.\n[2] Example B. Machine learning in remote sensing. Example Remote Sensing 8(1), 2019.", 9.5)
doc.save(out)
print("saved", out, len(doc), "pages")
