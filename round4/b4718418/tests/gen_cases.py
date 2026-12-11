#!/usr/bin/env python3
"""Generate two self-test microscopy cases under tests/."""
import json
import os

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))

OME_TMPL = """<?xml version="1.0" encoding="UTF-8"?>
<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06">
  <Image ID="Image:0" Name="{name}">
    <Pixels ID="Pixels:0" DimensionOrder="XYCZT" Type="uint16" SizeX="{w}" SizeY="{h}" SizeC="3" SizeT="1" SizeZ="1"
      PhysicalSizeX="0.1" PhysicalSizeY="0.1" PhysicalSizeXUnit="µm" PhysicalSizeYUnit="µm">
      <Channel ID="Channel:0:0" Name="DAPI" Color="-16776961"/>
      <Channel ID="Channel:0:1" Name="FITC" Color="-16711936"/>
      <Channel ID="Channel:0:2" Name="TexasRed" Color="-65536"/>
    </Pixels>
  </Image>
</OME>"""


def make_stack(seed: int, shape=(96, 120), n=3):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]]
    stack = []
    for c in range(n):
        base = (0.2 + 0.1 * c) * 65535
        blob = 4000 * np.exp(-((xx - 60 + 8 * c) ** 2 + (yy - 40 + 6 * c) ** 2) / 300.0)
        noise = rng.normal(0, 300, shape)
        stack.append(np.clip(base + blob + noise, 0, 65535).astype(np.uint16))
    return stack


def save_tiff(path: str, stack: list, ome: str | None = None) -> None:
    imgs = [Image.fromarray(arr) for arr in stack]
    if ome:
        imgs[0].save(path, save_all=True, append_images=imgs[1:], tiffinfo={270: ome})
    else:
        imgs[0].save(path, save_all=True, append_images=imgs[1:])


def main() -> None:
    # case 1: sidecar JSON metadata
    d = os.path.join(HERE, "two_samples", "in")
    os.makedirs(d, exist_ok=True)
    for i, name in enumerate(["sample_A", "sample_B"]):
        save_tiff(os.path.join(d, name + ".tif"), make_stack(10 + i))
        json.dump({"pixel_size_um": 0.1, "bit_depth": 16,
                   "channels": ["DAPI", "FITC", "TexasRed"],
                   "channel_colors": ["#3B7DD8", "#37B04B", "#D84A3B"]},
                  open(os.path.join(d, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump({"case_id": "two_samples", "figure_width_inches": 6.0, "scale_bar_um": 10},
              open(os.path.join(d, "figure.json"), "w", encoding="utf-8"), ensure_ascii=False)

    # case 2: OME-XML embedded in TIFF
    d2 = os.path.join(HERE, "ome_only", "in")
    os.makedirs(d2, exist_ok=True)
    stack = make_stack(30)
    ome = OME_TMPL.format(name="ome_sample", w=120, h=96)
    save_tiff(os.path.join(d2, "ome_sample.tif"), stack, ome=ome)
    json.dump({"case_id": "ome_only", "figure_width_inches": 5.0},
              open(os.path.join(d2, "figure.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print("generated 2 cases under", HERE)


if __name__ == "__main__":
    main()
