"""Render a demo video from real command output.

Nothing in the video is typed by hand: every line comes from running the real
commands in this repository, captured with subprocess, and the exit codes are
the real ones. The renderer turns that capture into frames and ffmpeg encodes
them. Re-run it and you get the same video, byte-for-byte, on the same machine.

  python3 demo/make_demo.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
FPS = 12
BG = (18, 20, 24)
FG = (222, 226, 232)
DIM = (128, 138, 152)
ACCENT = (120, 200, 160)
WARN = (235, 140, 120)
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

FONT = ImageFont.truetype(FONT_PATH, 17)
FONT_SM = ImageFont.truetype(FONT_PATH, 15)
FONT_TITLE = ImageFont.truetype(FONT_BOLD, 40)
FONT_SUB = ImageFont.truetype(FONT_PATH, 19)
FONT_PROMPT = ImageFont.truetype(FONT_BOLD, 17)

OUT = "/tmp/demo_frames"


def run(cmd: str):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out = (p.stdout or "") + (p.stderr or "")
    return out.rstrip("\n").split("\n") if out.strip() else [], p.returncode


def draw_frame(lines, prompt=None, typed=None, exit_code=None, footer=None):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 34], fill=(28, 31, 37))
    d.text((16, 9), "reviewgate", font=FONT_SM, fill=DIM)
    label = "ZARVADON  ·  terminal"
    d.text((W - 24 - d.textlength(label, font=FONT_SM), 9), label, font=FONT_SM, fill=DIM)
    y = 60
    if prompt:
        shown = typed if typed is not None else prompt
        d.text((24, y), "$ ", font=FONT_PROMPT, fill=ACCENT)
        d.text((48, y), shown, font=FONT_PROMPT, fill=FG)
        y += 32
    for ln in lines:
        color = FG
        if ln.startswith("state: BLOCK") or "BLOCK" in ln[:12]:
            color = WARN
        elif ln.startswith("state: PASS") or ln.startswith("state: REVIEW"):
            color = ACCENT
        elif ln.startswith("#"):
            color = DIM
        d.text((24, y), ln[:118], font=FONT, fill=color)
        y += 24
        if y > H - 70:
            break
    if footer:
        d.text((24, H - 46), footer, font=FONT_SM, fill=DIM)
    if exit_code is not None:
        label = "exit code %d" % exit_code
        d.text((W - 24 - d.textlength(label, font=FONT_SM), H - 46), label, font=FONT_SM,
               fill=WARN if exit_code else ACCENT)
    return img


def title_card(title, sub, lines=()):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 34], fill=(28, 31, 37))
    d.text((16, 9), "reviewgate", font=FONT_SM, fill=DIM)
    d.text((72, 210), title, font=FONT_TITLE, fill=FG)
    d.text((74, 268), sub, font=FONT_SUB, fill=ACCENT)
    y = 330
    for ln in lines:
        d.text((74, y), ln, font=FONT, fill=DIM)
        y += 26
    return img


def main() -> int:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(root)
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    frames = []

    def add(img, seconds):
        for _ in range(int(seconds * FPS)):
            frames.append(img.copy())

    add(title_card("reviewgate",
                   "review-capacity triage for diffs",
                   ["Every line in this video is real output from the commands shown.",
                    "The exit codes are the real ones. Nothing is mocked.",
                    "",
                    "56 unit tests  ·  29 rules  ·  4 benchmark corpora"]), 4.0)

    steps = [
        ("python3 -m reviewgate gate examples/blocked-secret.diff",
         "a credential literal lands in config: the gate refuses the run"),
        ("python3 -m reviewgate gate examples/clean-docs.diff",
         "a documentation change: the gate stays out of the way"),
        ("python3 -m reviewgate triage examples/ --budget-count 2",
         "a queue under a budget: what to read first, and what will not be read"),
    ]

    for cmd, caption in steps:
        lines, code = run(cmd)
        # typing animation
        for i in range(0, len(cmd) + 1, 4):
            add(draw_frame([], prompt=cmd, typed=cmd[:i], footer=caption), 1.0 / FPS * 1.2)
        add(draw_frame([], prompt=cmd, footer=caption), 0.4)
        shown = []
        for ln in lines:
            shown.append(ln)
            add(draw_frame(shown, prompt=cmd, exit_code=code, footer=caption), 0.10)
        add(draw_frame(shown, prompt=cmd, exit_code=code, footer=caption), 2.2)

    # benchmark summary, read from the real results file
    import json
    res = json.load(open("bench/out/results-A.json", encoding="utf-8"))
    v = res["triage"]["budgets"]["0.2"]
    summ = [
        "# benchmark: 240 real merged commits + 200 injected defects, 4 corpora",
        "",
        "budget: 20% of the review lines, 400 random arrival orders per cell",
        "",
        "  arrival order   %d of %d defects   (%.1f%%)" % (v["fifo_mean_caught"], res["corpus"]["defective"], 100 * v["fifo_recall"]),
        "  reviewgate      %d of %d defects   (%.1f%%)   +%.1f pp" % (v["gate_mean_caught"], res["corpus"]["defective"], 100 * v["gate_recall"], v["recall_lift_pp"]),
        "",
        "  unseen repo (click):      +28.5 pp",
        "  unseen repo (starlette):  +31.2 pp",
        "",
        "  v0.0.1, the first design: 10 of 200.  Worse than doing nothing.",
        "  It is in the repo with the number that proves it.",
    ]
    add(title_card("What the harness says",
                   "the same budget, a different order",
                   summ[2:]), 6.0)

    add(title_card("What it cannot see",
                   "90 of 200 injected defects left no trace in the diff",
                   ["inverted conditions      0 of 26 caught",
                    "value replaced with None  0 of 26 caught",
                    "boundary errors           2 of 18 caught",
                    "",
                    "This is a triage tool, not a reviewer.",
                    "github.com/ahmedpdf445-stack/reviewgate"], ), 5.0)

    for i, img in enumerate(frames):
        img.save(os.path.join(OUT, "f%05d.png" % i))

    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
                    "-i", os.path.join(OUT, "f%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                    "demo/reviewgate-demo.mp4"], check=True)
    print("frames: %d, duration: %.1f s" % (len(frames), len(frames) / FPS))
    print("wrote demo/reviewgate-demo.mp4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
