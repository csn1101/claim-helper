"""Make scan-like test images (PNG/JPEG) from the synthetic sample letters.

These simulate what real users will upload: a clean scan, a phone photo, and a poor photo.
The pictures only contain the FICTIONAL letters. Needs Pillow and numpy (test tooling only):
    pip install pillow numpy
    python scripts/make_scans.py            writes sample_scans/ and sample_scans/index.json

The pictures are made with fixed random numbers, so running it twice gives the same images.
"""
import json
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sample_scans"

SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
HINDI = "/usr/share/fonts/truetype/freefont/FreeSerif.ttf"

# (folder, letter file, font, [qualities])
JOBS = [
    ("sample_letters", "letter_01_pre_existing.txt", SANS, ["clean", "phone", "poor"]),
    ("sample_letters", "letter_05_room_rent_deduction.txt", MONO, ["clean", "phone"]),
    ("sample_letters", "letter_13_no_clause_cited.txt", SANS, ["phone"]),
    ("sample_letters_hard", "hard_02_scan_noise.txt", SANS, ["phone"]),
    ("sample_letters_hard", "hard_09_date_of_issue_label.txt", SANS, ["phone"]),
    ("sample_letters_hard", "hard_04_hindi.txt", HINDI, ["clean", "phone"]),
]

PAGE = (1240, 1754)  # A4 at about 150 dpi
MARGIN = 90
FONT_SIZE = 27


def render_page(text: str, font_path: str) -> Image.Image:
    """Black text on white paper, wrapped to the page width. The page grows if the letter is long."""
    font = ImageFont.truetype(font_path, FONT_SIZE)
    probe = ImageDraw.Draw(Image.new("L", (10, 10)))
    max_width = PAGE[0] - 2 * MARGIN
    char_width = probe.textlength("n", font=font) or 14
    wrap_at = max(20, int(max_width / char_width * 1.05))
    lines = []
    for paragraph in text.splitlines():
        lines += textwrap.wrap(paragraph, width=wrap_at, replace_whitespace=False, drop_whitespace=False) or [""]
    line_height = int(FONT_SIZE * 1.45)
    height = max(PAGE[1], 2 * MARGIN + line_height * len(lines))
    image = Image.new("L", (PAGE[0], height), 255)
    draw = ImageDraw.Draw(image)
    for number, line in enumerate(lines):
        draw.text((MARGIN, MARGIN + number * line_height), line, font=font, fill=20)
    return image


def add_noise(image: Image.Image, sigma: float, rng) -> Image.Image:
    array = np.asarray(image, dtype=np.float32)
    array += rng.normal(0, sigma, array.shape)
    return Image.fromarray(np.clip(array, 0, 255).astype(np.uint8))


def add_shading(image: Image.Image, strength: float) -> Image.Image:
    """Darker towards one corner, like uneven light on a phone photo."""
    width, height = image.size
    x = np.linspace(0, 1, width)[None, :]
    y = np.linspace(0, 1, height)[:, None]
    factor = 1 - strength * (0.6 * x + 0.4 * y)
    return Image.fromarray(np.clip(np.asarray(image, dtype=np.float32) * factor, 0, 255).astype(np.uint8))


def degrade(page: Image.Image, quality: str, rng):
    """Return (image, file extension, save options)."""
    if quality == "clean":
        return add_noise(page, 3, rng), ".png", {}
    if quality == "phone":
        image = page.rotate(1.5, expand=True, fillcolor=235, resample=Image.BICUBIC)
        image = add_shading(image, 0.18).filter(ImageFilter.GaussianBlur(0.9))
        return add_noise(image, 6, rng), ".jpg", {"quality": 70}
    # poor: crooked, soft, low resolution, grainy
    image = page.rotate(-3.0, expand=True, fillcolor=225, resample=Image.BICUBIC)
    small = image.resize((int(image.width * 0.6), int(image.height * 0.6)), Image.BILINEAR)
    image = small.resize(image.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.4))
    image = add_shading(image, 0.3)
    return add_noise(image, 13, rng), ".jpg", {"quality": 40}


def main():
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(2026)
    index = {}
    for folder, letter, font_path, qualities in JOBS:
        text = (ROOT / folder / letter).read_text(encoding="utf-8")
        page = render_page(text, font_path)
        for quality in qualities:
            image, extension, options = degrade(page, quality, rng)
            name = f"scan_{Path(letter).stem}_{quality}{extension}"
            image.save(OUT / name, **options)
            index[name] = {"letter": f"{folder}/{letter}", "quality": quality}
            print("wrote", name)
    (OUT / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()