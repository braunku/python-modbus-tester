"""Cut the reference node picture into module graphics for the rack view.

    python tools/make_module_images.py assets/wago_reference.png app/static/img/modules

Requires Pillow (dev only - the generated PNGs are committed). The printed part
numbers are blanked; the web UI writes the detected part number on top.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

# x ranges of each module in the reference picture (1624 x 908)
SLICES = {
    "coupler": (0, 427),
    "602": (427, 535),
    "di16": (535, 643),   # 750-1405
    "do16": (643, 751),   # 750-1504
    "613": (751, 859),
    "di8": (859, 967),    # 750-430
    "do8": (967, 1076),   # 750-530
    "ai8": (1076, 1185),  # 750-463 (8 LED panel)
    "ai4": (1185, 1293),  # 750-455 (4 round LEDs)
    "ao": (1293, 1401),   # 750-550
    "serial": (1401, 1509),  # 750-652
    "600": (1509, 1617),
}
# blank the printed label (box in slice coordinates) -> filled with body colour
BLANK_BOTTOM = (4, 826, 104, 872)
BLANK_TOP = (4, 2, 104, 32)        # 16-channel modules carry their label on top
KEEP_LABEL = {"coupler", "613"}   # 602/600 labels are re-drawn by the web page

# LED positions (centre x, y) - must match app/static/app.js
LED8 = [(35.5, 129.5), (35.5, 148), (35.5, 167.5), (35.5, 185.5),
        (73.5, 129.5), (73.5, 148), (73.5, 167.5), (73.5, 185.5)]
LED16 = [(x, y) for y in (121, 143.5, 165.5, 188, 212, 234.5, 256, 279.5) for x in (37.5, 70.5)]
LED4 = [(22.5, 139), (67.5, 139), (22.5, 179.5), (67.5, 179.5)]
# template -> (positions, shape, (w, h), fill, outline)   "off" state painted into the image
LEDS_OFF = {
    "di8": (LED8, "rect", (16, 8), (110, 113, 116), (80, 83, 86)),
    "do8": (LED8, "rect", (16, 8), (110, 113, 116), (80, 83, 86)),
    "ai8": (LED8, "rect", (20, 10), (110, 113, 116), (80, 83, 86)),
    "serial": (LED8, "rect", (18, 11), (110, 113, 116), (80, 83, 86)),
    "di16": (LED16, "rect", (13, 12), (200, 206, 200), (128, 134, 128)),
    "do16": (LED16, "rect", (13, 12), (200, 206, 200), (128, 134, 128)),
    "ai4": (LED4, "round", (31, 31), (138, 141, 145), (108, 111, 115)),
    "ao": (LED4, "round", (31, 31), (138, 141, 145), (108, 111, 115)),
}


# coupler status LEDs painted "off" (LINK 1, LINK 2, MS, NS, I/O); the page animates LINK 1 and I/O
COUPLER_LEDS = [(302, 94, 327, 119), (302, 142, 327, 167), (301, 190, 327, 217), (301, 239, 327, 266),
                (301, 287, 327, 314)]


def main(src, dst):
    im = Image.open(src).convert("RGB")
    out = Path(dst)
    out.mkdir(parents=True, exist_ok=True)
    for name, (a, b) in SLICES.items():
        c = im.crop((a, 0, b, im.height))
        if name not in KEEP_LABEL:
            d = ImageDraw.Draw(c)
            box = BLANK_TOP if name in ("di16", "do16") else BLANK_BOTTOM
            body = c.getpixel((box[0] + 2, box[1] - 4 if box[1] > 10 else box[3] + 4))
            d.rectangle(box, fill=body)
        if name == "coupler":
            d = ImageDraw.Draw(c)
            for box in COUPLER_LEDS:
                d.rectangle(box, fill=(150, 153, 157), outline=(60, 62, 65), width=2)
        if name in LEDS_OFF:
            pos, shape, (w, h), fill, outline = LEDS_OFF[name]
            d = ImageDraw.Draw(c)
            for x, y in pos:
                box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
                if shape == "round":
                    d.ellipse(box, fill=fill, outline=outline, width=2)
                else:
                    d.rectangle(box, fill=fill, outline=outline)
        c.save(out / f"{name}.png", optimize=True)
        print(name, c.size)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
