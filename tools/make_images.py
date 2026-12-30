#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate FABL Product Lab brand images (icons, OG banner, article diagram).

Requires Pillow. Run once; the outputs are committed with the repo.
    python3 tools/make_images.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
ASSETS = ROOT / "assets"

INK = (11, 43, 45)
TEAL = (14, 110, 106)
TEAL_DEEP = (10, 83, 80)
MINT = (127, 211, 198)
MINT_2 = (211, 232, 228)
AMBER = (227, 169, 74)
WHITE = (255, 255, 255)
BG = (246, 249, 249)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans-Bold.ttf",
]
FONT_REG_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/local/lib/python3.12/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf",
]


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for path in (FONT_CANDIDATES if bold else FONT_REG_CANDIDATES):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_mark(draw: ImageDraw.ImageDraw, x: int, y: int, size: int, radius_ratio: float = 0.28) -> None:
    """Brand mark: rounded square + flask silhouette + amber dot."""
    r = int(size * radius_ratio)
    draw.rounded_rectangle([x, y, x + size, y + size], radius=r, fill=INK)
    # flask body (trapezoid) and neck
    pad = size * 0.24
    bx0, bx1 = x + pad, x + size - pad
    top = y + size * 0.30
    bottom = y + size * 0.74
    neck_w = size * 0.16
    cx = x + size / 2
    draw.polygon(
        [
            (cx - neck_w / 2, top),
            (cx + neck_w / 2, top),
            (bx1, bottom),
            (bx0, bottom),
        ],
        fill=MINT,
    )
    draw.rectangle([cx - neck_w / 2, y + size * 0.20, cx + neck_w / 2, top + 1], fill=MINT)
    # liquid line
    draw.line([(bx0 + size * 0.05, bottom - size * 0.06), (bx1 - size * 0.05, bottom - size * 0.06)], fill=INK, width=max(2, int(size * 0.03)))
    # amber dot
    dr = size * 0.075
    draw.ellipse([x + size * 0.71 - dr, y + size * 0.20 - dr, x + size * 0.71 + dr, y + size * 0.20 + dr], fill=AMBER)


def grid(canvas: Image.Image, step: int = 40, color=(10, 43, 45, 16)) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    w, h = canvas.size
    for gx in range(0, w, step):
        d.line([(gx, 0), (gx, h)], fill=color, width=1)
    for gy in range(0, h, step):
        d.line([(0, gy), (w, gy)], fill=color, width=1)
    canvas.alpha_composite(layer)


def make_og() -> None:
    W, H = 1200, 630
    img = Image.new("RGBA", (W, H), BG + (255,))
    grid(img)
    d = ImageDraw.Draw(img)
    # right-side layer stack
    bx, by = 760, 120
    bw, bh, gap = 360, 52, 26
    shades = [TEAL_DEEP, TEAL, (18, 163, 150), MINT, AMBER]
    for i, color in enumerate(shades):
        y = by + i * (bh + gap)
        d.rounded_rectangle([bx, y, bx + bw - i * 14, y + bh], radius=10, fill=color)
    # magnifier over the stack
    mx, my, mr = 986, 118, 78
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], outline=INK, width=6)
    d.line([(mx + mr * 0.72, my + mr * 0.72), (mx + mr * 1.35, my + mr * 1.35)], fill=INK, width=9)
    # left text block
    draw_mark(d, 84, 96, 74)
    d.text((84, 200), "FABL Product Lab", font=font(64), fill=INK)
    d.text((86, 286), "PRODUCT ANALYSIS  ·  INGREDIENT  ·  EVIDENCE", font=font(20), fill=TEAL)
    d.line([(86, 336), (206, 336)], fill=AMBER, width=5)
    d.text((86, 368), "Ingredient · Formulation · Technology", font=font(28, bold=False), fill=(34, 56, 58))
    d.text((86, 408), "Evidence · Cautions", font=font(28, bold=False), fill=(34, 56, 58))
    d.text((86, 500), "lab.atomyfabl.com", font=font(22), fill=(83, 107, 109))
    img.convert("RGB").save(ASSETS / "og-default.png", "PNG", optimize=True)


def make_article_image() -> None:
    W, H = 1200, 630
    img = Image.new("RGBA", (W, H), INK + (255,))
    # soft radial teal glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for i in range(60, 0, -1):
        alpha = int(3.2 * i)
        rad = int(i * 9)
        gd.ellipse(
            [W - 260 - rad, 80 - rad, W - 260 + rad, 80 + rad],
            fill=(18, 163, 150, min(alpha, 90)),
        )
    img.alpha_composite(glow)
    d = ImageDraw.Draw(img)
    # five layers
    layers = [
        (140, 150, 900, 56, (25, 122, 117)),
        (170, 226, 830, 56, (18, 163, 150)),
        (200, 302, 760, 56, (127, 211, 198)),
        (230, 378, 690, 56, (211, 232, 228)),
        (260, 454, 600, 56, AMBER),
    ]
    labels = ["01", "02", "03", "04", "05"]
    for idx, (x, y, w, h, color) in enumerate(layers):
        d.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=color)
        text_color = INK if color in (MINT_2, MINT, AMBER) else (255, 255, 255)
        d.text((x + 22, y + h / 2 - 13), labels[idx], font=font(24), fill=text_color)
        dots = "  ".join(["·"] * max(1, int((w - 120) / 22)))
        d.text((x + 76, y + h / 2 - 12), dots, font=font(22, bold=False), fill=text_color)
    # magnifier
    cx, cy, r = 700, 300, 150
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255), width=7)
    d.line([(cx + r * 0.73, cy + r * 0.73), (cx + r * 1.32, cy + r * 1.32)], fill=(255, 255, 255), width=13)
    d.ellipse([cx - 26, cy - 26, cx + 26, cy + 26], outline=AMBER, width=7)
    # brand line
    d.text((1028, 548), "FABL", font=font(30), fill=(127, 211, 198))
    d.text((1028, 582), "Product Lab", font=font(18, bold=False), fill=(169, 195, 193))
    img.convert("RGB").save(ASSETS / "001-what-we-analyze" / "img-1.png", "PNG", optimize=True)


def make_icons() -> None:
    for size, name in ((512, "icon-512.png"), (192, "icon-192.png"), (180, "apple-touch-icon.png")):
        img = Image.new("RGBA", (size, size), INK + (255,))
        d = ImageDraw.Draw(img)
        draw_mark(d, 0, 0, size, radius_ratio=0.0)
        img.convert("RGB").save(STATIC / name, "PNG", optimize=True)


def make_favicon() -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">
  <rect width="40" height="40" rx="11" fill="#0b2b2d"/>
  <path d="M16.6 8.5h6.8v2.6h-4.1l-.4 3.6h3.9v2.6h-4.3l-.8 5.7a2.8 2.8 0 0 1-2.8 2.4h-1.4l.6-2.6h.5c.3 0 .4-.2.5-.4l.4-3-2.6-.8.7-2.5 2.1.6.4-2.9h-1.3z" fill="#7fd3c6"/>
  <circle cx="27.4" cy="12" r="2" fill="#e3a94a"/>
  <path d="M11 31h18" stroke="#7fd3c6" stroke-width="2" stroke-linecap="round" opacity=".55"/>
</svg>
"""
    (STATIC / "favicon.svg").write_text(svg, encoding="utf-8")


def make_manifest() -> None:
    manifest = {
        "name": "FABL Product Lab",
        "short_name": "FABL Lab",
        "description": "FABL Product Lab — 제품을 성분·배합·기술·근거·주의로 나누어 읽는 9개국어 제품 분석 연구소",
        "lang": "ko",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#f6f9f9",
        "theme_color": "#0b2b2d",
        "categories": ["health", "productivity", "shopping"],
        "icons": [
            {"src": "/assets/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/assets/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/assets/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    import json

    (STATIC / "manifest.webmanifest").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> int:
    (ASSETS / "001-what-we-analyze").mkdir(parents=True, exist_ok=True)
    STATIC.mkdir(parents=True, exist_ok=True)
    make_og()
    make_article_image()
    make_icons()
    make_favicon()
    make_manifest()
    for p in [
        ASSETS / "og-default.png",
        ASSETS / "001-what-we-analyze" / "img-1.png",
        STATIC / "icon-192.png",
        STATIC / "icon-512.png",
        STATIC / "apple-touch-icon.png",
        STATIC / "favicon.svg",
        STATIC / "manifest.webmanifest",
    ]:
        print(f"  {p.relative_to(ROOT)}  {p.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
