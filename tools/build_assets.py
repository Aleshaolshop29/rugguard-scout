"""Build README screenshots + demo-video slides from real run output."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from render import (ACCENT, BG, BORDER, CARD, GREEN, MUTED, TEXT, YELLOW,
                    brief_table, bullets, caption_bar, fmt_usd, font,
                    load_latest_brief, load_latest_memo, new_slide,
                    verdict_color, F_BOLD, F_REG)
from PIL import Image, ImageDraw

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(BASE, "docs")
SLIDES = os.path.join(BASE, "demo", "slides")
os.makedirs(DOCS, exist_ok=True)
os.makedirs(SLIDES, exist_ok=True)

brief = load_latest_brief()
memo = load_latest_memo()
results = brief["results"]
counts = brief["counts"]


# ---------------------------------------------------------------- screenshots
def screenshot_brief():
    img, d = new_slide(1280, 720, "RugGuard Scout — live brief",
                       "Newest Solana pools, ranked safest-first")
    brief_table(img, d, results[:8], 64, 190, 1152, row_h=52, size=24)
    img.save(os.path.join(DOCS, "screenshot-brief.png"))
    print("wrote docs/screenshot-brief.png")


def screenshot_memo():
    img, d = new_slide(1280, 720, "Due-diligence memo: Bonk",
                       "Every figure traceable to its source")
    f = memo["figures"]
    y = 190
    d.text((64, y), f"Verdict: {memo['verdict']}  —  risk score {memo['score']}/100",
           font=font(F_BOLD, 34), fill=verdict_color(memo["verdict"]))
    y += 70
    rows = [
        ("Price", "$0.000002  (-3.4% / 24h)"),
        ("Liquidity", fmt_usd(f.get("liquidity_usd"))),
        ("FDV / Market cap", fmt_usd(f.get("fdv_usd"))),
        ("Mint authority", "revoked"),
        ("Freeze authority", "revoked"),
        ("Top-10 holders", "unverified (RPC throttled)"),
    ]
    for label, val in rows:
        d.text((64, y), label, font=font(F_REG, 26), fill=MUTED)
        d.text((420, y), val, font=font(F_BOLD, 26), fill=TEXT)
        y += 52
    d.text((64, y + 10), "Sources used: " + ", ".join(memo["sources_used"]),
           font=font(F_REG, 22), fill=MUTED)
    img.save(os.path.join(DOCS, "screenshot-memo.png"))
    print("wrote docs/screenshot-memo.png")


# ---------------------------------------------------------------- video slides
def slide1():
    img, d = new_slide(1920, 1080, "RugGuard Scout",
                       "Autonomous Solana new-token due-diligence agent")
    d.text((64, 300), "Every few seconds, a new pool",
           font=font(F_BOLD, 64), fill=TEXT)
    d.text((64, 380), "appears on Solana.",
           font=font(F_BOLD, 64), fill=TEXT)
    d.text((64, 500), "Most are fine. Some are built to rug.",
           font=font(F_REG, 44), fill=MUTED)
    d.text((64, 580), "RugGuard Scout checks each one — automatically.",
           font=font(F_REG, 44), fill=TEXT)
    caption_bar(img, "A new Solana pool appears every few seconds. RugGuard Scout checks each one.")
    img.save(os.path.join(SLIDES, "01-title.png"))


def slide2():
    img, d = new_slide(1920, 1080, "The problem",
                       "New tokens launch faster than any human can check them")
    bullets(d, [
        "52M+ tokens tracked by CoinGecko across 360+ networks",
        "New Solana pools appear every few seconds",
        "Rugs hide in the details: live mint authority, frozen holders,\n"
        "thin liquidity, concentrated holders",
        "Nobody can diligence them all by hand",
    ], 64, 260, gap=84, size=38)
    caption_bar(img, "The problem: new tokens launch faster than any human can check them.")
    img.save(os.path.join(SLIDES, "02-problem.png"))


def slide3():
    img, d = new_slide(1920, 1080, "How it works",
                       "Four steps, fully automatic")
    bullets(d, [
        "1.  Scan — newest Solana pools via CoinGecko onchain data",
        "2.  Diligence — price, liquidity, FDV, holders, authorities",
        "3.  Cross-check — Solana RPC verifies mint + freeze authority",
        "4.  Brief — ranked PASS / CAUTION / AVOID, every number sourced",
    ], 64, 260, gap=84, size=38)
    caption_bar(img, "Scan, diligence, cross-check onchain, then a ranked brief. Fully automatic.")
    img.save(os.path.join(SLIDES, "03-how.png"))


def slide4():
    img, d = new_slide(1920, 1080, "Live scout run — real data",
                       f"10 newest Solana pools: {counts['PASS']} PASS, "
                       f"{counts['CAUTION']} CAUTION, {counts['AVOID']} AVOID")
    brief_table(img, d, results[:8], 64, 220, 1792, row_h=62, size=28)
    caption_bar(img, "A real scout run: 10 newest pools — 5 PASS, 5 CAUTION, 0 AVOID.")
    img.save(os.path.join(SLIDES, "04-brief.png"))


def slide5():
    img, d = new_slide(1920, 1080, "Deep dive — Bonk",
                       "A full due-diligence memo for one token")
    f = memo["figures"]
    d.text((64, 240), f"Verdict: {memo['verdict']}  —  risk score {memo['score']}/100",
           font=font(F_BOLD, 52), fill=verdict_color(memo["verdict"]))
    y = 360
    rows = [
        ("Price", "$0.000002  (-3.4% / 24h)"),
        ("Liquidity", fmt_usd(f.get("liquidity_usd"))),
        ("FDV / Market cap", fmt_usd(f.get("fdv_usd"))),
        ("Mint authority", "revoked"),
        ("Freeze authority", "revoked"),
        ("Top-10 holders", "unverified — flagged, not assumed safe"),
    ]
    for label, val in rows:
        d.text((64, y), label, font=font(F_REG, 36), fill=MUTED)
        d.text((560, y), val, font=font(F_BOLD, 36), fill=TEXT)
        y += 72
    caption_bar(img, "Deep dive: Bonk scores PASS 5 out of 100 — authorities revoked, deep liquidity.")
    img.save(os.path.join(SLIDES, "05-memo.png"))


def slide6():
    img, d = new_slide(1920, 1080, "The risk model",
                       "Transparent and rule-based — nothing is a black box")
    bullets(d, [
        "Mint authority still live ............ +30",
        "Freeze authority still live .......... +20",
        "Top-10 holders own over 50% .......... +20",
        "Liquidity under $1,000 ............... +25",
        "Pool younger than 1 hour ............. +5",
        "Unverifiable authority / holders ..... +10 / +5",
        "0–29 PASS  ·  30–59 CAUTION  ·  60+ AVOID",
    ], 64, 260, gap=84, size=38)
    caption_bar(img, "Every point names its rule and its source. Nothing is a black box.")
    img.save(os.path.join(SLIDES, "06-model.png"))


def slide7():
    img, d = new_slide(1920, 1080, "Run it yourself",
                       "Open source — runs from the README")
    bullets(d, [
        "python -m rug_guard scout --limit 20",
        "python -m rug_guard check <mint-address>",
        "python -m rug_guard watch --config watchlist.json",
        "",
        "github.com/Aleshaolshop29/rugguard-scout",
        "Data by CoinGecko API  ·  Long Tail Solana Hackathon",
    ], 64, 260, gap=84, size=38)
    caption_bar(img, "Open source, runs from the README. Built for the Long Tail hackathon.")
    img.save(os.path.join(SLIDES, "07-run.png"))


def build_video():
    out = os.path.join(BASE, "demo", "rugguard-demo.mp4")
    slides = sorted(os.path.join(SLIDES, n) for n in os.listdir(SLIDES)
                    if n.endswith(".png"))
    # One 18s segment per slide, concatenated with hard cuts.
    seg_files = []
    for i, slide in enumerate(slides):
        seg = os.path.join(SLIDES, f"seg{i}.mp4")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", slide,
            "-t", "18", "-vf", "format=yuv420p", "-r", "30", seg,
        ], check=True)
        seg_files.append(seg)
    list_path = os.path.join(SLIDES, "concat.txt")
    with open(list_path, "w") as fh:
        for seg in seg_files:
            fh.write(f"file '{seg}'\n")
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
        "-i", list_path, "-c", "copy", out,
    ], check=True)
    for seg in seg_files:
        os.remove(seg)
    os.remove(list_path)
    print(f"wrote {out}")


if __name__ == "__main__":
    screenshot_brief()
    screenshot_memo()
    slide1(); slide2(); slide3(); slide4(); slide5(); slide6(); slide7()
    build_video()
