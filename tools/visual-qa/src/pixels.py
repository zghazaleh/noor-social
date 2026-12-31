#!/usr/bin/env python3
"""Pixel helpers for noor-visual-qa: content bounds, contrast sampling, failure annotations, contact sheet.
Reads a JSON job from argv[1]."""
import json, sys
from PIL import Image, ImageDraw, ImageFont
import numpy as np

def lum(c):
    c = np.asarray(c, dtype=float) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]

def contrast(a, b):
    la, lb = float(lum(a)), float(lum(b))
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)

def content_bounds(content_png, full_png):
    im = Image.open(content_png)
    if im.mode == "RGBA":
        a = np.array(im)[:, :, 3]
        mask = a > 8
    else:
        mask = None
    if mask is None or mask.all():
        # opaque: compare with nothing; fall back to difference from modal colour
        rgb = np.array(im.convert("RGB")).astype(int)
        corners = np.concatenate([rgb[:4, :4].reshape(-1, 3), rgb[:4, -4:].reshape(-1, 3)])
        bg = np.median(corners, axis=0)
        mask = (np.abs(rgb - bg).sum(axis=2) > 24)
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    return {"l": int(xs.min()), "t": int(ys.min()), "r": int(xs.max()) + 1, "b": int(ys.max()) + 1}

def sample_contrast(full_png, items):
    img = np.array(Image.open(full_png).convert("RGB")).astype(int)
    H, W = img.shape[:2]
    out = []
    for it in items:
        worst = None
        for r in it["rects"]:
            # skip rects outside the captured image (off-screen carousel slides etc.)
            if r["r"] <= 0 or r["l"] >= W or r["b"] <= 0 or r["t"] >= H:
                continue
            if (r["r"] - r["l"]) < 10 or (r["b"] - r["t"]) < 8:
                continue
            x0, y0 = max(0, int(r["l"]) - 3), max(0, int(r["t"]) - 3)
            x1, y1 = min(W, int(r["r"]) + 4), min(H, int(r["b"]) + 4)
            if x1 <= x0 or y1 <= y0:
                continue
            patch = img[y0:y1, x0:x1].reshape(-1, 3)
            q = patch // 8
            keys, counts = np.unique(q, axis=0, return_counts=True)
            order = np.argsort(-counts)
            bg = patch[np.all(q == keys[order[0]], axis=1)].mean(axis=0)
            # foreground: glyph-core pixels = those farthest from the background colour.
            # Anti-aliased edge pixels sit between fg and bg, so take the far tail.
            dist = np.abs(patch - bg).sum(axis=1)
            far = np.sort(dist)[::-1]
            if len(far) < 6 or far[2] <= 60:
                continue
            k = max(3, int(len(far) * 0.04))
            thresh = far[min(k, len(far) - 1)]
            core = patch[dist >= max(thresh, 60)]
            if len(core) < 3:
                continue
            fg = np.median(core, axis=0)
            c = contrast(fg, bg)
            if worst is None or c < worst["ratio"]:
                worst = {"ratio": round(c, 2), "fg": [int(v) for v in fg], "bg": [int(v) for v in bg]}
        out.append(worst)
    return out

def annotate(src, dst, boxes, label):
    im = Image.open(src).convert("RGB")
    d = ImageDraw.Draw(im)
    for b in boxes:
        try:
            d.rectangle([b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3], outline=(220, 30, 30), width=3)
        except Exception:
            pass
    d.rectangle([0, 0, im.width, 34], fill=(220, 30, 30))
    d.text((8, 8), label[:160], fill=(255, 255, 255))
    im.save(dst)

def font(size):
    for p in ["/workspace/noor-growth-drafts/reels/src/fonts/IBMPlexSansArabic-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()

def contact(items, dst, title, cols=6, thumb_w=260):
    f = font(16); ft = font(22)
    thumbs = []
    for it in items:
        im = Image.open(it["png"]).convert("RGB")
        h = int(im.height * thumb_w / im.width)
        thumbs.append((im.resize((thumb_w, h)), it))
    if not thumbs:
        Image.new("RGB", (400, 100), "white").save(dst); return
    cols = min(cols, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    label_h = 44
    cell_h = max(t.height for t, _ in thumbs) + label_h
    pad = 12
    W = cols * (thumb_w + pad) + pad
    H = rows * (cell_h + pad) + pad + 40
    sheet = Image.new("RGB", (W, H), (235, 232, 226))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 10), title, fill=(28, 28, 30), font=ft)
    for i, (t, it) in enumerate(thumbs):
        cx = pad + (i % cols) * (thumb_w + pad)
        cy = 40 + pad + (i // cols) * (cell_h + pad)
        ok = it["status"] == "PASS"
        d.rectangle([cx - 3, cy - 3, cx + thumb_w + 3, cy + t.height + 3], outline=(40, 140, 70) if ok else (200, 40, 40), width=3)
        sheet.paste(t, (cx, cy))
        d.text((cx, cy + t.height + 6), it["label"][:34], fill=(28, 28, 30), font=f)
        d.text((cx, cy + t.height + 24), it["status"] + (" " + it.get("failed", "") if not ok else ""), fill=(40, 140, 70) if ok else (200, 40, 40), font=f)
    sheet.save(dst)

def side_by_side(a, b, dst, la, lb):
    ia = Image.open(a).convert("RGB"); ib = Image.open(b).convert("RGB")
    h = 900
    ia = ia.resize((int(ia.width * h / ia.height), h)); ib = ib.resize((int(ib.width * h / ib.height), h))
    out = Image.new("RGB", (ia.width + ib.width + 36, h + 40), (235, 232, 226))
    out.paste(ia, (12, 32)); out.paste(ib, (ia.width + 24, 32))
    d = ImageDraw.Draw(out); f = font(18)
    d.text((12, 6), la, fill=(28, 28, 30), font=f); d.text((ia.width + 24, 6), lb, fill=(28, 28, 30), font=f)
    out.save(dst)

if __name__ == "__main__":
    job = json.load(open(sys.argv[1]))
    res = {}
    op = job["op"]
    if op == "content_bounds":
        res = content_bounds(job["content"], job.get("full"))
    elif op == "contrast":
        res = sample_contrast(job["png"], job["items"])
    elif op == "annotate":
        annotate(job["src"], job["dst"], job["boxes"], job["label"])
    elif op == "contact":
        contact(job["items"], job["dst"], job["title"], job.get("cols", 6))
    elif op == "side":
        side_by_side(job["a"], job["b"], job["dst"], job["la"], job["lb"])
    print(json.dumps(res))
