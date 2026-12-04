"""Render RugGuard Scout screenshots + demo-video slides with PIL.

Dark theme, DejaVu fonts. All numbers come from real run output
(reports/*.json), never invented.
"""

import json
import os

from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = "/usr/share/fonts/truetype/dejavu"
F_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")
F_REG = os.path.join(FONT_DIR, "DejaVuSans.ttf")
F_MONO = os.path.join(FONT_DIR, "DejaVuSansMono.ttf")

BG = (13, 17, 23)
CARD = (22, 27, 34)
BORDER = (48, 54, 61)
TEXT = (230, 237, 243)
MUTED = (139, 148, 158)
GREEN = (63, 185, 80)
YELLOW = (210, 153, 34)
RED = (248, 81, 73)
ACCENT = (88, 166, 255)
CAPTION_BG = (10, 12, 16)


def font(path, size):
    return ImageFont.truetype(path, size)


def verdict_color(verdict):
    return {"PASS": GREEN, "CAUTION": YELLOW, "AVOID": RED}.get(verdict, TEXT)


def fmt_usd(v):
    if v is None:
        return "n/a"
    if v >= 1_000_000:
        return f"${v / 1_000_000:.2f}M"
    if v >= 1_000:
        return f"${v:,.0f}"
    return f"${v:,.0f}"


def new_slide(w, h, title, subtitle=None):
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 6], fill=ACCENT)
    d.text((64, 48), title, font=font(F_BOLD, 54), fill=TEXT)
    if subtitle:
        d.text((64, 118), subtitle, font=font(F_REG, 28), fill=MUTED)
    d.text((64, h - 48), "RugGuard Scout  ·  Data by CoinGecko API",
           font=font(F_REG, 20), fill=MUTED)
    return img, d


def caption_bar(img, text, size=30):
    """Bottom caption strip with narration text."""
    d = ImageDraw.Draw(img)
    w, h = img.size
    bar_h = 96
    d.rectangle([0, h - bar_h, w, h], fill=CAPTION_BG)
    d.rectangle([0, h - bar_h, w, h - bar_h + 2], fill=BORDER)
    d.text((64, h - bar_h + 28), text, font=font(F_REG, size), fill=TEXT)
    return img


def bullets(d, items, x, y, gap=64, size=30, color=TEXT, bullet_color=ACCENT):
    for text in items:
        d.text((x, y), "▸", font=font(F_BOLD, size), fill=bullet_color)
        d.text((x + 44, y), text, font=font(F_REG, size), fill=color)
        y += gap
    return y


def brief_table(img, d, results, x, y, w, row_h=58, size=26):
    """Draw the ranked brief table. results: list of memo payloads."""
    headers = ["Token", "Score", "Verdict", "Liquidity", "FDV", "Mint auth"]
    widths = [0.26, 0.10, 0.14, 0.18, 0.16, 0.16]
    xs = [x]
    for wd in widths[:-1]:
        xs.append(xs[-1] + int(w * wd))
    d.rectangle([x, y, x + w, y + row_h], fill=CARD)
    for xi, htxt in zip(xs, headers):
        d.text((xi + 12, y + 14), htxt, font=font(F_BOLD, size), fill=MUTED)
    y += row_h
    for r in results:
        f = r["figures"]
        d.line([x, y, x + w, y], fill=BORDER)
        color = verdict_color(r["verdict"])
        vals = [
            r["token"]["name"][:18],
            str(r["score"]),
            r["verdict"],
            fmt_usd(f.get("liquidity_usd")),
            fmt_usd(f.get("fdv_usd")),
            "LIVE" if f.get("mint_authority") else "revoked",
        ]
        for xi, val, is_verdict in zip(xs, vals, [False, False, True, False, False, False]):
            d.text((xi + 12, y + 14), val,
                   font=font(F_BOLD if is_verdict else F_REG, size),
                   fill=color if is_verdict else TEXT)
        y += row_h
    return y


def load_latest_brief():
    reports = os.path.join(BASE, "reports")
    names = sorted(n for n in os.listdir(reports)
                   if n.startswith("brief-") and n.endswith(".json"))
    with open(os.path.join(reports, names[-1])) as fh:
        return json.load(fh)


def load_latest_memo(prefix="memo-DezXAZ8z"):
    reports = os.path.join(BASE, "reports")
    names = sorted(n for n in os.listdir(reports)
                   if n.startswith(prefix) and n.endswith(".json"))
    with open(os.path.join(reports, names[-1])) as fh:
        return json.load(fh)
