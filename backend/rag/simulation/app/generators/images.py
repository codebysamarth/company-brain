"""
Synthetic image generation.

We do NOT fetch or embed real photos — that would make the sandbox depend
on network access and licensing, and it isn't the point of this exercise
(the point is exercising the ingestion pipeline's multi-modal *handling*,
not image realism). Instead we render simple, distinct-looking PNGs with
Pillow: a "screenshot" (window chrome + fake UI), a "diagram" (boxes and
arrows), a "chart" (a fake bar chart), or a "photo" (a solid-color card,
standing in for a whiteboard/product photo). Each gets real alt-text,
caption and surrounding_context so the ETL pipeline's Requirement 10 /
Property 26 (image-derived chunk handling) has something genuine to chew on.
"""
from __future__ import annotations

import os
import random
import uuid

from PIL import Image, ImageDraw, ImageFont

from app.config import settings

KINDS = ["screenshot", "diagram", "chart", "photo"]

_PALETTE = [
    (0x2E, 0x86, 0xAB), (0xA2, 0x3B, 0x72), (0xF1, 0x8F, 0x01),
    (0x3B, 0x1F, 0x2B), (0x11, 0x9D, 0xA4), (0x6A, 0x4C, 0x93),
]

try:
    _FONT = ImageFont.load_default(size=18)
    _FONT_SM = ImageFont.load_default(size=13)
except TypeError:  # older Pillow without size kwarg
    _FONT = ImageFont.load_default()
    _FONT_SM = _FONT


def _bg(size, color):
    return Image.new("RGB", size, color)


def _draw_screenshot(draw: ImageDraw.ImageDraw, w: int, h: int, title: str):
    draw.rectangle([0, 0, w, 36], fill=(0xE5, 0xE5, 0xEA))
    for i, c in enumerate([(0xFF, 0x5F, 0x56), (0xFF, 0xBD, 0x2E), (0x27, 0xC9, 0x3F)]):
        draw.ellipse([12 + i * 22, 12, 24 + i * 22, 24], fill=c)
    draw.text((100, 10), title[:60], fill=(0x33, 0x33, 0x33), font=_FONT)
    y = 60
    for _ in range(6):
        bw = random.randint(int(w * 0.3), int(w * 0.85))
        draw.rectangle([24, y, 24 + bw, y + 14], fill=(0xD8, 0xD8, 0xDC))
        y += 28


def _draw_diagram(draw: ImageDraw.ImageDraw, w: int, h: int, title: str):
    draw.text((20, 16), title[:60], fill=(0x22, 0x22, 0x22), font=_FONT)
    boxes = [(60, 90), (280, 90), (500, 90), (280, 240)]
    color = random.choice(_PALETTE)
    for i, (x, y) in enumerate(boxes):
        draw.rectangle([x, y, x + 160, y + 60], outline=color, width=3)
        draw.text((x + 12, y + 22), f"stage {i + 1}", fill=color, font=_FONT_SM)
    for (x1, y1), (x2, y2) in zip(boxes, boxes[1:]):
        draw.line([x1 + 160, y1 + 30, x2, y2 + 30], fill=color, width=3)


def _draw_chart(draw: ImageDraw.ImageDraw, w: int, h: int, title: str):
    draw.text((20, 16), title[:60], fill=(0x22, 0x22, 0x22), font=_FONT)
    base_y = h - 60
    x = 60
    color = random.choice(_PALETTE)
    for _ in range(7):
        bh = random.randint(40, h - 140)
        draw.rectangle([x, base_y - bh, x + 40, base_y], fill=color)
        x += 60
    draw.line([40, base_y, w - 40, base_y], fill=(0x22, 0x22, 0x22), width=2)


def _draw_photo(draw: ImageDraw.ImageDraw, w: int, h: int, title: str):
    color = random.choice(_PALETTE)
    draw.rectangle([0, 0, w, h], fill=color)
    draw.rectangle([20, 20, w - 20, h - 20], outline=(255, 255, 255), width=4)
    draw.text((36, 36), title[:60], fill=(255, 255, 255), font=_FONT)


_DRAWERS = {
    "screenshot": _draw_screenshot,
    "diagram": _draw_diagram,
    "chart": _draw_chart,
    "photo": _draw_photo,
}

_ALT_TEMPLATES = {
    "screenshot": "Screenshot of {topic} showing the relevant UI panel",
    "diagram": "Architecture diagram illustrating {topic}",
    "chart": "Bar chart summarizing metrics related to {topic}",
    "photo": "Photo reference related to {topic}",
}

_CAPTION_TEMPLATES = {
    "screenshot": "Screenshot — {topic}",
    "diagram": "Diagram: {topic}",
    "chart": "Chart: {topic} (last 7 days)",
    "photo": "Attached photo — {topic}",
}


def generate_image(topic: str, kind: str | None = None) -> dict:
    """Render a synthetic image to disk and return its metadata dict
    (caller is responsible for creating the MediaAsset row)."""
    kind = kind or random.choice(KINDS)
    w, h = (900, 560) if kind != "photo" else (700, 500)
    img = _bg((w, h), (0xFA, 0xFA, 0xFA) if kind != "photo" else (255, 255, 255))
    draw = ImageDraw.Draw(img)
    _DRAWERS[kind](draw, w, h, topic)

    filename = f"{uuid.uuid4().hex}.png"
    media_dir = settings.media_root
    os.makedirs(media_dir, exist_ok=True)
    path = os.path.join(media_dir, filename)
    img.save(path, format="PNG")

    return {
        "filename": filename,
        "file_path": path,
        "content_type": "image/png",
        "width": w,
        "height": h,
        "kind": kind,
        "alt_text": _ALT_TEMPLATES[kind].format(topic=topic),
        "caption": _CAPTION_TEMPLATES[kind].format(topic=topic),
        "surrounding_context": f"Shared while discussing: {topic}.",
    }
