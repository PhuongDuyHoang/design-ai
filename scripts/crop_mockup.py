#!/usr/bin/env python3
"""
crop_mockup.py - Helper to inspect a t-shirt/apparel mockup image, optionally crop
tightly around the printed graphic, and report resolution, dominant ink colors,
and estimated artwork aspect ratio (W/H).

Usage:
  python crop_mockup.py --image "<path>" --out "<crop_out.png>" [--box x0,y0,x1,y1]
"""

import argparse
import json
import os
import sys
import numpy as np
from PIL import Image


def analyze_colors(rgb_arr: np.ndarray, k: int = 5):
    """Simple dominant color sampling (ignoring low-saturation mid/dark shirt tones)."""
    import cv2

    hsv = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2HSV)
    s = hsv[:, :, 1]
    v = hsv[:, :, 2]

    # Sample pixels that stand out (either saturated ink or very bright/white ink)
    mask = (s > 45) | (v > 210)
    pts = rgb_arr[mask]
    if len(pts) < 50:
        pts = rgb_arr.reshape(-1, 3)

    if len(pts) > 20000:
        idx = np.random.default_rng(42).choice(len(pts), 20000, replace=False)
        pts = pts[idx]

    pts_f = pts.astype(np.float32)
    k = min(k, max(1, len(pts_f)))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 1.0)
    _, labels, centers = cv2.kmeans(
        pts_f, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS
    )
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)

    palette = []
    total = float(counts.sum())
    for i in order:
        c = np.clip(np.round(centers[i]), 0, 255).astype(int)
        palette.append(
            {
                "hex": "#%02X%02X%02X" % (c[0], c[1], c[2]),
                "rgb": [int(c[0]), int(c[1]), int(c[2])],
                "share_pct": round(counts[i] / total * 100.0, 1),
            }
        )
    return palette


def main():
    parser = argparse.ArgumentParser(description="Inspect and crop POD mockup graphic")
    parser.add_argument("--image", required=True, help="Path to mockup image")
    parser.add_argument("--out", help="Optional path to save cropped graphic PNG")
    parser.add_argument(
        "--box",
        help="Optional crop box as x0,y0,x1,y1 in pixels OR normalized 0..1 floats (e.g. 0.25,0.35,0.75,0.88)",
    )
    parser.add_argument("--colors", type=int, default=5, help="Number of palette clusters")
    args = parser.parse_args()

    img = Image.open(args.image).convert("RGB")
    w, h = img.size

    crop = img
    box_px = [0, 0, w, h]
    if args.box:
        vals = [float(v.strip()) for v in args.box.split(",")]
        if len(vals) != 4:
            sys.exit("--box must have 4 comma-separated values: x0,y0,x1,y1")
        if max(vals) <= 1.0:
            box_px = [
                int(round(vals[0] * w)),
                int(round(vals[1] * h)),
                int(round(vals[2] * w)),
                int(round(vals[3] * h)),
            ]
        else:
            box_px = [int(round(v)) for v in vals]
        box_px[0] = max(0, min(w - 1, box_px[0]))
        box_px[1] = max(0, min(h - 1, box_px[1]))
        box_px[2] = max(box_px[0] + 1, min(w, box_px[2]))
        box_px[3] = max(box_px[1] + 1, min(h, box_px[3]))
        crop = img.crop(tuple(box_px))

    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        crop.save(args.out)

    cw, ch = crop.size
    palette = analyze_colors(np.array(crop), k=args.colors)

    report = {
        "source_image": os.path.abspath(args.image),
        "source_size": [w, h],
        "crop_box_px": box_px,
        "crop_size": [cw, ch],
        "crop_aspect_wh": round(cw / ch, 4),
        "saved_crop": os.path.abspath(args.out) if args.out else None,
        "dominant_colors": palette,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
