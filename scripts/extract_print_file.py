#!/usr/bin/env python3
"""
extract_print_file.py - Production POD T-Shirt Print File Extractor & Layout Engine.

Converts a clean flat 2D artwork (on solid black, white, or chroma background) OR an
already-transparent PNG into a razor-sharp, print-ready transparent RGBA PNG at 300 DPI
following the POD Max-Width Top-Aligned Print Layout Standard:
  - Canvas default: 4500 x 5100 px (15 x 17 in @ 300 DPI)
  - Left & Right margin: 25 px each (artwork fills 4450 px = 98.9% of print width)
  - Top margin: 30 px (tight to upper print border)
  - Bottom space: open naturally according to artwork aspect ratio (min 30 px floor)

Modes:
  - spot          : 1-3 flat spot colors on pure black (#000000) or pure white (#FFFFFF).
                    Uses linear color unmixing + cubic smoothstep upscaling for true vector-sharp
                    300 DPI edges with ZERO halo and ZERO stair-stepping.
  - dark-vignette : Full-color / shaded / atmospheric dark-shirt illustrations on pure black
                    (#000000) with soft lamp glow, moody shadows, or faded edges. Preserves 100%
                    solid interior blacks & ink outlines while softly feathering outer dark glow
                    into transparent alpha (Photoshop-grade dark-shirt DTG blend). Pairs natively
                    with local Upscayl AI 4x super-resolution (--upscayl ultrasharp-4x).
  - color         : Full-color / shaded / vintage / gradient illustrations with crisp outer edges
                    on uniform solid background (#000000, #FFFFFF, #00FF00, #FF00FF). Uses distance
                    matting, background color decontamination, optional Upscayl 4x upscale, and
                    crisp alpha-ramp cleanup for DTG/DTF white underbase safety.
  - reframe       : Input is already a transparent RGBA PNG. Cleans stray dust/haze, tight-crops,
                    upscales crisply, and places onto the exact POD print canvas.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image


UPSCAYL_CANDIDATE_BINS = [
    r"C:\Program Files\Upscayl\resources\bin\upscayl-bin.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Upscayl\resources\bin\upscayl-bin.exe"),
]
UPSCAYL_CANDIDATE_MODELS = [
    r"C:\Program Files\Upscayl\resources\models",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Upscayl\resources\models"),
]


def find_upscayl() -> Tuple[Optional[str], Optional[str]]:
    """Locate local Upscayl CLI binary and models directory."""
    bin_path = shutil.which("upscayl-bin") or shutil.which("upscayl-bin.exe")
    if not bin_path:
        for cand in UPSCAYL_CANDIDATE_BINS:
            if os.path.isfile(cand):
                bin_path = cand
                break
    models_dir = None
    if bin_path:
        sibling = os.path.normpath(os.path.join(os.path.dirname(bin_path), "..", "models"))
        if os.path.isdir(sibling):
            models_dir = sibling
    if not models_dir:
        for cand in UPSCAYL_CANDIDATE_MODELS:
            if os.path.isdir(cand):
                models_dir = cand
                break
    return bin_path, models_dir


def auto_select_upscayl_model(input_path: str) -> Tuple[str, dict]:
    """
    Automatically choose the best Upscayl 4x model based on artwork texture characteristics.
    Defaults to 'ultrasharp-4x' (best overall sharpness & texture fidelity for POD prints:
    vintage, painterly, shaded, textured, realistic, halftone). Only selects 'digital-art-4x'
    when the image is clearly flat cel-shaded anime/cartoon digital art (very low interior
    micro-texture + high share of flat uniform regions).
    """
    rgb = np.array(Image.open(input_path).convert("RGB")).astype(np.float32)
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]

    # Focus on visible non-background interior pixels (exclude pure black/white/chroma flat canvas)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.hypot(gx, gy)

    # Detect foreground (non-uniform-border pixels)
    bg = detect_corner_bg(rgb)
    fg = np.linalg.norm(rgb - bg[None, None, :], axis=2) > 25.0
    # Erode away strong outer/ink edges (grad < 25) to measure purely INTERIOR fill texture
    interior_fill = fg & (grad < 25.0)
    if interior_fill.sum() < 500:
        return "ultrasharp-4x", {"reason": "fallback_default_ultrasharp"}

    # High-pass micro-texture energy inside filled regions
    blur = cv2.GaussianBlur(gray, (0, 0), sigmaX=1.2)
    hp = np.abs(gray - blur)
    med_hp = float(np.median(hp[interior_fill]))
    p85_hp = float(np.percentile(hp[interior_fill], 85))
    flat_ratio = float((hp[interior_fill] < 1.2).mean())

    # True flat cel-shaded anime/cartoon digital art has ultra-flat uniform fills
    # (med_hp < 0.40, p85_hp < 1.25, flat_ratio > 0.82). Everything else (shaded, painterly,
    # vintage, textured, realistic) defaults to 'ultrasharp-4x' for peak sharpness & detail.
    is_flat_digital = (med_hp < 0.40) and (p85_hp < 1.25) and (flat_ratio > 0.82)
    chosen = "digital-art-4x" if is_flat_digital else "ultrasharp-4x"
    stats = {
        "chosen": chosen,
        "reason": "flat_cel_shaded_digital_art" if is_flat_digital else "textured_shaded_or_painterly_default_ultrasharp",
        "interior_micro_texture_median": round(med_hp, 3),
        "interior_micro_texture_p85": round(p85_hp, 3),
        "interior_flat_ratio": round(flat_ratio, 3),
    }
    return chosen, stats


def run_upscayl_4x(
    input_path: str,
    model_name: str = "ultrasharp-4x",
    scale: int = 4,
    gpu_id: str = "0",
    tta: bool = True,
    threads: str = "2:4:2",
) -> Tuple[str, dict]:
    """Run local Upscayl AI super-resolution on GPU (with optional TTA 8-pass mode) and return upscaled path + metadata."""
    bin_path, models_dir = find_upscayl()
    if not bin_path or not models_dir:
        raise FileNotFoundError(
            "Upscayl CLI (upscayl-bin.exe) or models directory not found. Install Upscayl or pass --upscayl none."
        )

    auto_info = None
    if model_name.lower() == "auto":
        model_name, auto_info = auto_select_upscayl_model(input_path)

    param_file = os.path.join(models_dir, f"{model_name}.param")
    if not os.path.isfile(param_file):
        avail = sorted(
            os.path.splitext(f)[0]
            for f in os.listdir(models_dir)
            if f.endswith(".param")
        )
        raise ValueError(f"Upscayl model '{model_name}' not found in {models_dir}. Available: {avail}")

    tmp_dir = tempfile.mkdtemp(prefix="pod_upscayl_")
    out_path = os.path.join(tmp_dir, "upscayled_4x.png")
    cmd = [
        bin_path,
        "-i",
        os.path.abspath(input_path),
        "-o",
        out_path,
        "-m",
        models_dir,
        "-n",
        model_name,
        "-s",
        str(scale),
        "-g",
        str(gpu_id),
        "-j",
        str(threads),
        "-f",
        "png",
    ]
    if tta:
        cmd.append("-x")
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not os.path.isfile(out_path):
        raise RuntimeError(
            f"Upscayl failed (exit {proc.returncode}): {(proc.stderr or proc.stdout)[-800:]}"
        )
    # Extract detected GPU name from Vulkan log if present
    gpu_detected = None
    for line in (proc.stderr + "\n" + proc.stdout).splitlines():
        if line.strip().startswith(f"[{gpu_id} ") and "]" in line:
            gpu_detected = line.strip().split("]", 1)[0].lstrip("[")
            break
    im = Image.open(out_path)
    meta = {
        "enabled": True,
        "engine": bin_path,
        "model": model_name,
        "scale": scale,
        "gpu_id": str(gpu_id),
        "gpu_detected": gpu_detected,
        "tta_8pass": bool(tta),
        "threads": str(threads),
        "upscaled_size_px": list(im.size),
    }
    if auto_info:
        meta["auto_selection"] = auto_info
    return out_path, meta


def _border_connected(bin_mask: np.ndarray) -> np.ndarray:
    """Return boolean mask of foreground components in bin_mask connected to any image border."""
    num, labels = cv2.connectedComponents(bin_mask.astype(np.uint8), connectivity=4)
    if num <= 1:
        return np.zeros(bin_mask.shape, dtype=bool)
    border_labels = np.unique(
        np.concatenate([labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]])
    )
    border_labels = border_labels[border_labels > 0]
    return np.isin(labels, border_labels)


def parse_hex_color(hex_str: str) -> np.ndarray:
    s = hex_str.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Invalid hex color: {hex_str}")
    return np.array([int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)], dtype=np.float32)


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def detect_corner_bg(rgb: np.ndarray, patch: int = 16) -> np.ndarray:
    """Estimate uniform background RGB from the 4 image corners."""
    h, w = rgb.shape[:2]
    p = min(patch, h // 8, w // 8)
    corners = np.concatenate(
        [
            rgb[:p, :p].reshape(-1, 3),
            rgb[:p, w - p :].reshape(-1, 3),
            rgb[h - p :, :p].reshape(-1, 3),
            rgb[h - p :, w - p :].reshape(-1, 3),
        ],
        axis=0,
    )
    return np.median(corners, axis=0).astype(np.float32)


def clean_dust_alpha(alpha: np.ndarray, min_area: int = 30) -> Tuple[np.ndarray, int]:
    """Remove tiny isolated dust components while preserving anti-aliased borders of kept shapes."""
    if min_area <= 0:
        return alpha, 0
    binary = (alpha > 0.25).astype(np.uint8)
    num, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    keep = np.zeros(num, dtype=np.float32)
    removed = 0
    for i in range(1, num):
        if stats[i, cv2.CC_STAT_AREA] >= min_area:
            keep[i] = 1.0
        else:
            removed += 1
    if removed == 0:
        return alpha, 0
    mask_keep = keep[labels]
    mask_keep = cv2.dilate(mask_keep, np.ones((5, 5), np.uint8))
    return alpha * mask_keep, removed


def auto_detect_spot_colors(
    rgb: np.ndarray, bg: np.ndarray, num_colors: int
) -> List[np.ndarray]:
    """Cluster foreground pixels far from bg into `num_colors` pure spot colors."""
    diff = np.linalg.norm(rgb - bg[None, None, :], axis=2)
    fg_mask = (diff > 55.0).astype(np.uint8)
    # Erode slightly to avoid antialiased border mixes when sampling pure ink cores
    eroded = cv2.erode(fg_mask, np.ones((3, 3), np.uint8)) > 0
    pts = rgb[eroded]
    if len(pts) < 100:
        pts = rgb[fg_mask > 0]
    if len(pts) == 0:
        raise RuntimeError("No foreground pixels detected against background.")

    if len(pts) > 40000:
        idx = np.random.default_rng(42).choice(len(pts), 40000, replace=False)
        pts = pts[idx]

    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
    _, labels, centers = cv2.kmeans(
        pts.astype(np.float32), num_colors, None, criteria, 5, cv2.KMEANS_PP_CENTERS
    )
    # Order by descending pixel count (largest/boldest first)
    counts = np.bincount(labels.flatten(), minlength=num_colors)
    order = np.argsort(-counts)
    return [centers[i].astype(np.float32) for i in order]


def compute_layout(
    crop_w: int,
    crop_h: int,
    canvas_w: int,
    canvas_h: int,
    margin_x: int,
    margin_top: int,
    margin_bottom_min: int,
    align_y: str = "top",
    aspect_y_scale: float = 1.0,
) -> Tuple[int, int, int, int]:
    """
    Compute (target_w, target_h, offset_x, offset_y) under the POD Max-Width Top-Aligned rule:
      - Maximize width to (canvas_w - 2 * margin_x).
      - Height follows aspect ratio (* aspect_y_scale).
      - If height exceeds (canvas_h - margin_top - margin_bottom_min), fit by height instead.
      - Center horizontally; align to margin_top vertically (or center if align_y == 'center').
    """
    eff_ratio_hw = (crop_h / float(crop_w)) * aspect_y_scale
    max_w = canvas_w - 2 * margin_x
    max_h = canvas_h - margin_top - margin_bottom_min

    tw = max_w
    th = int(round(tw * eff_ratio_hw))
    if th > max_h:
        th = max_h
        tw = int(round(th / eff_ratio_hw))

    ox = (canvas_w - tw) // 2
    if align_y == "center":
        oy = (canvas_h - th) // 2
    else:
        oy = margin_top
    return tw, th, ox, oy


def extract_spot_mode(
    rgb: np.ndarray,
    bg: np.ndarray,
    spot_colors_src: Optional[List[np.ndarray]],
    spot_colors_out: Optional[List[np.ndarray]],
    num_colors: int,
    canvas_w: int,
    canvas_h: int,
    margin_x: int,
    margin_top: int,
    margin_bottom_min: int,
    align_y: str,
    aspect_y_scale: float,
    min_dust_area: int,
) -> Tuple[np.ndarray, dict]:
    """
    Exact linear unmixing for 1-3 flat spot colors on pure black or pure white background,
    followed by cubic smoothstep upscaling for razor-sharp vector-grade 300 DPI edges.
    Layer 0 sits on TOP (foreground), subsequent layers sit beneath it seamlessly.
    """
    if spot_colors_src is None:
        spot_colors_src = auto_detect_spot_colors(rgb, bg, num_colors)
    if spot_colors_out is None:
        spot_colors_out = [c.copy() for c in spot_colors_src]
    if len(spot_colors_out) != len(spot_colors_src):
        raise ValueError("Number of output spot colors must match source spot colors.")

    k = len(spot_colors_src)
    # Shift coordinates relative to background so background == (0,0,0)
    delta_img = rgb - bg[None, None, :]
    basis = np.stack([c - bg for c in spot_colors_src], axis=1)  # 3 x k
    pinv = np.linalg.pinv(basis)  # k x 3
    W = (delta_img.reshape(-1, 3) @ pinv.T).reshape(rgb.shape[0], rgb.shape[1], k)
    W = np.clip(W, 0.0, 1.0)

    # Zero out JPEG background ringing noise
    bg_dist = np.linalg.norm(delta_img, axis=2)
    W[bg_dist < 22.0] = 0.0
    W[W < 0.08] = 0.0

    # Measure exact tight fg bounds using actual edge midpoint (~0.45) so zero second resize is needed
    fg = W.max(axis=2) > 0.45
    ys, xs = np.where(fg)
    if len(xs) == 0:
        raise RuntimeError("No foreground found after unmixing.")

    x_min, x_max = int(xs.min()), int(xs.max())
    y_min, y_max = int(ys.min()), int(ys.max())
    tight_w = x_max - x_min + 1
    tight_h = y_max - y_min + 1

    # Compute exact layout based on TIGHT artwork dimensions so margins are exact
    tw_tight, th_tight, ox, oy = compute_layout(
        tight_w,
        tight_h,
        canvas_w,
        canvas_h,
        margin_x,
        margin_top,
        margin_bottom_min,
        align_y=align_y,
        aspect_y_scale=aspect_y_scale,
    )

    # Single-pass exact affine cubic upscale directly into target dimensions (with 4px safety pad)
    pad_out = 4
    scale_x = (tw_tight - 1.0) / max(tight_w - 1.0, 1.0)
    scale_y = (th_tight - 1.0) / max(tight_h - 1.0, 1.0)
    up_w = tw_tight + 2 * pad_out
    up_h = th_tight + 2 * pad_out
    M_aff = np.array(
        [
            [scale_x, 0.0, pad_out - x_min * scale_x],
            [0.0, scale_y, pad_out - y_min * scale_y],
        ],
        dtype=np.float32,
    )

    # Upscale each spot coverage field in a single cubic pass + crisp smoothstep
    alphas = []
    dust_removed = []
    for i in range(k):
        w_up = cv2.warpAffine(
            W[:, :, i],
            M_aff,
            (up_w, up_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.0,
        )
        # Estimate stroke thickness: thinner line-art layers use slightly gentler threshold
        area_ratio = float((W[y_min : y_max + 1, x_min : x_max + 1, i] > 0.5).mean())
        if area_ratio < 0.08:
            e0, e1 = 0.38, 0.54
        else:
            e0, e1 = 0.43, 0.57
        a_i = smoothstep(e0, e1, w_up)
        a_i, rem = clean_dust_alpha(a_i, min_area=min_dust_area)
        alphas.append(a_i)
        dust_removed.append(rem)

    # Composite back-to-front (Layer k-1 at bottom ... Layer 0 on top)
    # Prevent 1px pinhole gaps at layer boundaries by expanding lower layer slightly under upper layer
    a_acc = alphas[k - 1].copy()
    rgb_premul = a_acc[:, :, None] * spot_colors_out[k - 1][None, None, :]

    for i in range(k - 2, -1, -1):
        a_top = alphas[i]
        a_bot_dil = cv2.dilate(a_acc, np.ones((5, 5), np.uint8))
        seam = (a_top > 0.05) & (a_bot_dil > 0.30)
        if np.any(seam):
            scale_fill = np.where(
                seam & (a_acc > 1e-4),
                np.maximum(a_acc, a_bot_dil) / np.maximum(a_acc, 1e-4),
                1.0,
            )
            rgb_premul = np.where(
                (seam & (a_acc <= 1e-4))[:, :, None],
                a_bot_dil[:, :, None] * spot_colors_out[k - 1][None, None, :],
                rgb_premul * scale_fill[:, :, None],
            )
            a_acc = np.where(seam, np.maximum(a_acc, a_bot_dil), a_acc)

        # Porter-Duff source-over
        rgb_premul = (
            a_top[:, :, None] * spot_colors_out[i][None, None, :]
            + rgb_premul * (1.0 - a_top)[:, :, None]
        )
        a_acc = a_top + a_acc * (1.0 - a_top)

    eps = 1e-6
    rgb_out = np.where(
        a_acc[:, :, None] > eps, rgb_premul / np.maximum(a_acc[:, :, None], eps), 0.0
    )
    rgb_u8 = np.clip(np.round(rgb_out), 0, 255).astype(np.uint8)
    alpha_u8 = np.clip(np.round(a_acc * 255.0), 0, 255).astype(np.uint8)
    rgb_u8[alpha_u8 == 0] = 0

    # Trim upscaled result strictly to actual non-zero alpha bbox and place directly (ZERO second resize!)
    ys_u, xs_u = np.where(alpha_u8 > 0)
    ux0, ux1 = int(xs_u.min()), int(xs_u.max()) + 1
    uy0, uy1 = int(ys_u.min()), int(ys_u.max()) + 1
    art_rgba = np.dstack([rgb_u8[uy0:uy1, ux0:ux1], alpha_u8[uy0:uy1, ux0:ux1]])
    ah, aw = art_rgba.shape[:2]

    # Place centered horizontally and tight to margin_top without any re-interpolation
    ox_f = max(0, (canvas_w - aw) // 2)
    oy_f = max(0, (canvas_h - ah) // 2) if align_y == "center" else margin_top
    if ox_f + aw > canvas_w or oy_f + ah > canvas_h:
        # Guardrail only if exceeded canvas bounds by a few pixels
        tw_f, th_f, ox_f, oy_f = compute_layout(
            aw, ah, canvas_w, canvas_h, margin_x, margin_top, margin_bottom_min, align_y=align_y
        )
        art_rgba = cv2.resize(art_rgba, (tw_f, th_f), interpolation=cv2.INTER_AREA)
        ah, aw = art_rgba.shape[:2]

    canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
    canvas[oy_f : oy_f + ah, ox_f : ox_f + aw] = art_rgba

    meta = {
        "mode": "spot",
        "bg_detected_rgb": [int(round(v)) for v in bg],
        "spot_colors_src": [
            "#%02X%02X%02X" % tuple(np.clip(np.round(c), 0, 255).astype(int))
            for c in spot_colors_src
        ],
        "spot_colors_out": [
            "#%02X%02X%02X" % tuple(np.clip(np.round(c), 0, 255).astype(int))
            for c in spot_colors_out
        ],
        "dust_removed_per_layer": dust_removed,
    }
    return canvas, meta


def extract_color_mode(
    rgb: np.ndarray,
    bg: np.ndarray,
    bg_tol: float,
    keep_interior: bool,
    canvas_w: int,
    canvas_h: int,
    margin_x: int,
    margin_top: int,
    margin_bottom_min: int,
    align_y: str,
    aspect_y_scale: float,
    min_dust_area: int,
    sharpen: float,
) -> Tuple[np.ndarray, dict]:
    """
    Full-color / shaded / vintage / gradient extraction from a uniform solid background
    (#000000, #FFFFFF, #00FF00, #FF00FF). Automatically uses VFX chroma spill matting +
    despill when background is pure neon magenta (#FF00FF) or chroma green (#00FF00) so
    both pure-black outlines and pure-white lettering extract with ZERO halo fringe.
    """
    h, w = rgb.shape[:2]
    is_chroma_magenta = (bg[0] > 215.0) and (bg[1] < 45.0) and (bg[2] > 215.0)
    is_chroma_green = (bg[1] > 215.0) and (bg[0] < 45.0) and (bg[2] < 45.0)

    if is_chroma_magenta or is_chroma_green:
        if is_chroma_magenta:
            spill = np.minimum(rgb[:, :, 0], rgb[:, :, 2]) - rgb[:, :, 1]
            bg_spill = float(min(bg[0], bg[2]) - bg[1])
            chroma_kind = "magenta"
        else:
            spill = rgb[:, :, 1] - np.maximum(rgb[:, :, 0], rgb[:, :, 2])
            bg_spill = float(bg[1] - max(bg[0], bg[2]))
            chroma_kind = "green"

        # Linear alpha directly from chroma spill (exact for black, white, and all colors)
        a_raw = 1.0 - np.clip((spill - 24.0) / max(bg_spill - 38.0, 60.0), 0.0, 1.0)

        # Restrict matting & despill strictly to edge zone around true chroma background
        bg_core = (spill > 65.0).astype(np.uint8)
        if keep_interior:
            bg_core = _border_connected(bg_core > 0).astype(np.uint8)
        dil_k = max(9, int(round(min(h, w) / 140.0)) | 1)
        edge_zone = cv2.dilate(bg_core, np.ones((dil_k, dil_k), np.uint8)) > 0
        alpha = np.where(edge_zone, a_raw, 1.0)

        # Unpremultiply RGB + dilate solid interior foreground outward for zero-fringe edges
        safe_a = np.maximum(alpha, 0.25)
        unpremul = np.clip(
            (rgb - (1.0 - alpha[:, :, None]) * bg[None, None, :]) / safe_a[:, :, None],
            0.0,
            255.0,
        )
        solid_clean = (alpha > 0.94) & (spill < 22.0)
        valid = solid_clean.astype(np.uint8)
        filled = rgb.copy()
        if np.any(solid_clean):
            for _ in range(6):
                kernel = np.ones((3, 3), np.uint8)
                sum_rgb = cv2.filter2D(filled * valid[:, :, None], -1, kernel)
                cnt = cv2.filter2D(valid.astype(np.float32), -1, kernel)
                need = (valid == 0) & (cnt > 0)
                filled = np.where(
                    need[:, :, None], sum_rgb / np.maximum(cnt[:, :, None], 1.0), filled
                )
                valid = np.where(need, 1, valid)

        fg_rgb = np.where((alpha > 0.72)[:, :, None], unpremul, filled)

        # Despill any residual chroma-subsampling bleed strictly inside edge_zone
        if is_chroma_magenta:
            rem_s = np.maximum(
                0.0, np.minimum(fg_rgb[:, :, 0], fg_rgb[:, :, 2]) - fg_rgb[:, :, 1] - 6.0
            )
            dm = edge_zone & (rem_s > 0.0)
            fg_rgb[:, :, 0] = np.where(dm, np.maximum(0.0, fg_rgb[:, :, 0] - rem_s), fg_rgb[:, :, 0])
            fg_rgb[:, :, 2] = np.where(dm, np.maximum(0.0, fg_rgb[:, :, 2] - rem_s), fg_rgb[:, :, 2])
        else:
            rem_s = np.maximum(
                0.0, fg_rgb[:, :, 1] - np.maximum(fg_rgb[:, :, 0], fg_rgb[:, :, 2]) - 6.0
            )
            dm = edge_zone & (rem_s > 0.0)
            fg_rgb[:, :, 1] = np.where(dm, np.maximum(0.0, fg_rgb[:, :, 1] - rem_s), fg_rgb[:, :, 1])
    else:
        chroma_kind = None
        dist = np.linalg.norm(rgb - bg[None, None, :], axis=2)

        # Soft distance matte in [0, 1]
        low = bg_tol * 0.55
        high = bg_tol * 1.45
        alpha = smoothstep(low, high, dist)

        if keep_interior:
            # Only knock out background connected to the outer border (preserves interior regions matching bg)
            exterior = _border_connected(dist < high)
            ext_band = cv2.dilate(exterior.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
            alpha = np.where(ext_band, alpha, 1.0)
            alpha = np.where(exterior & (dist < low), 0.0, alpha)

        # Decontaminate edge RGB from background color bleed (unpremultiply + local fg color bleed)
        fg_solid = alpha > 0.92
        fg_rgb = rgb.copy()
        if np.any(fg_solid):
            valid = fg_solid.astype(np.uint8)
            filled = rgb.copy()
            for _ in range(4):
                kernel = np.ones((3, 3), np.uint8)
                sum_rgb = cv2.filter2D(filled * valid[:, :, None], -1, kernel)
                cnt = cv2.filter2D(valid.astype(np.float32), -1, kernel)
                need = (valid == 0) & (cnt > 0)
                filled = np.where(
                    need[:, :, None], sum_rgb / np.maximum(cnt[:, :, None], 1.0), filled
                )
                valid = np.where(need, 1, valid)
            safe_a = np.maximum(alpha, 0.25)
            unpremul = np.clip(
                (rgb - (1.0 - alpha[:, :, None]) * bg[None, None, :]) / safe_a[:, :, None],
                0.0,
                255.0,
            )
            fg_rgb = np.where(
                (alpha > 0.75)[:, :, None],
                unpremul,
                np.where((alpha > 0.05)[:, :, None], filled, 0.0),
            )

    # Tight crop around foreground
    ys, xs = np.where(alpha > 0.35)
    if len(xs) == 0:
        raise RuntimeError("No foreground pixels found in color mode.")
    x_min, x_max = int(xs.min()), int(xs.max())
    y_min, y_max = int(ys.min()), int(ys.max())
    tight_w = x_max - x_min + 1
    tight_h = y_max - y_min + 1

    pad = 12
    x0 = max(0, x_min - pad)
    y0 = max(0, y_min - pad)
    x1 = min(w, x_max + pad + 1)
    y1 = min(h, y_max + pad + 1)
    rgb_c = fg_rgb[y0:y1, x0:x1]
    a_c = alpha[y0:y1, x0:x1]

    tw_tight, th_tight, _, _ = compute_layout(
        tight_w,
        tight_h,
        canvas_w,
        canvas_h,
        margin_x,
        margin_top,
        margin_bottom_min,
        align_y=align_y,
        aspect_y_scale=aspect_y_scale,
    )
    scale_x = tw_tight / float(tight_w)
    scale_y = th_tight / float(tight_h)
    up_w = int(round(rgb_c.shape[1] * scale_x))
    up_h = int(round(rgb_c.shape[0] * scale_y))

    interp_rgb = cv2.INTER_LANCZOS4 if up_w >= rgb_c.shape[1] else cv2.INTER_AREA
    rgb_up = cv2.resize(rgb_c, (up_w, up_h), interpolation=interp_rgb)
    if sharpen > 0:
        blur = cv2.GaussianBlur(rgb_up, (0, 0), sigmaX=1.2)
        rgb_up = np.clip(rgb_up + sharpen * (rgb_up - blur), 0.0, 255.0)

    a_up = cv2.resize(a_c, (up_w, up_h), interpolation=cv2.INTER_CUBIC if up_w >= a_c.shape[1] else cv2.INTER_AREA)
    # Smooth tiny pixel steps when upscaling from low-res, then crisp DTG/DTF edge smoothstep
    if scale_x > 1.8:
        a_up = cv2.GaussianBlur(a_up, (0, 0), sigmaX=1.8)
    elif scale_x > 1.0:
        a_up = cv2.GaussianBlur(a_up, (0, 0), sigmaX=0.9)
    a_up = smoothstep(0.35, 0.62, a_up)
    a_up, rem = clean_dust_alpha(a_up, min_area=min_dust_area)

    rgb_u8 = np.clip(np.round(rgb_up), 0, 255).astype(np.uint8)
    alpha_u8 = np.clip(np.round(a_up * 255.0), 0, 255).astype(np.uint8)
    rgb_u8[alpha_u8 == 0] = 0

    ys_u, xs_u = np.where(alpha_u8 > 0)
    art_rgba = np.dstack(
        [
            rgb_u8[ys_u.min() : ys_u.max() + 1, xs_u.min() : xs_u.max() + 1],
            alpha_u8[ys_u.min() : ys_u.max() + 1, xs_u.min() : xs_u.max() + 1],
        ]
    )
    ah, aw = art_rgba.shape[:2]
    tw_f, th_f, ox_f, oy_f = compute_layout(
        aw, ah, canvas_w, canvas_h, margin_x, margin_top, margin_bottom_min, align_y=align_y
    )
    if (tw_f, th_f) != (aw, ah):
        art_rgba = cv2.resize(art_rgba, (tw_f, th_f), interpolation=cv2.INTER_AREA)

    canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
    canvas[oy_f : oy_f + th_f, ox_f : ox_f + tw_f] = art_rgba

    meta = {
        "mode": "color",
        "chroma_key": chroma_kind,
        "bg_detected_rgb": [int(round(v)) for v in bg],
        "bg_tol": bg_tol,
        "keep_interior": keep_interior,
        "dust_removed": rem,
    }
    return canvas, meta


def extract_dark_vignette_mode(
    rgb: np.ndarray,
    canvas_w: int,
    canvas_h: int,
    margin_x: int,
    margin_top: int,
    margin_bottom_min: int,
    align_y: str,
    aspect_y_scale: float,
    lit_thresh: float = 20.0,
    black_cut: float = 3.5,
    feather_sigma: float = 7.5,
    sharpen: float = 0.0,
) -> Tuple[np.ndarray, dict]:
    """
    Photoshop-grade soft dark-vignette extraction for dark-shirt illustrations on pure #000000.
    Preserves 100% solid interior blacks & crisp ink outlines (e.g., black suits, sunglasses,
    dark outlines) while smoothly feathering atmospheric lamp-glow halos and dark vignette edges
    to transparent alpha = 0 so the graphic melts seamlessly into black/dark shirts.
    """
    h, w = rgb.shape[:2]

    # Compute smooth mask geometry at ~1024px working resolution (fast & artifact-free)
    work_s = min(1.0, 1024.0 / float(max(h, w)))
    wh, ww = max(64, int(round(h * work_s))), max(64, int(round(w * work_s)))
    sm = cv2.resize(rgb, (ww, wh), interpolation=cv2.INTER_AREA) if work_s < 1.0 else rgb

    lum = 0.299 * sm[:, :, 0] + 0.587 * sm[:, :, 1] + 0.114 * sm[:, :, 2]
    max_c = sm.max(axis=2)
    inten = np.maximum(lum, 0.85 * max_c)

    # 1. Solid foreground interior: clearly lit content -> close ink outlines -> fill all interior holes
    lit = (inten > lit_thresh).astype(np.uint8)
    closed = cv2.morphologyEx(
        lit, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    )
    solid_interior = ~_border_connected(closed == 0)

    # Pure-black exterior connected to image borders
    ext_pure_black = _border_connected(inten < black_cut)

    # Expand solid interior slightly to keep outer black ink outlines 100% opaque right to their border
    solid_with_outlines = (
        cv2.dilate(
            solid_interior.astype(np.uint8),
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)),
        )
        > 0
    ) & (~ext_pure_black)

    # 2. Soft atmospheric halo / lamp-glow / faded edge feather outside solid core
    inten_smooth = cv2.GaussianBlur(inten, (0, 0), sigmaX=feather_sigma)
    a_halo = smoothstep(max(1.2, black_cut * 0.5), max(14.0, lit_thresh * 0.85), np.maximum(inten, inten_smooth))
    a_halo = cv2.GaussianBlur(a_halo, (0, 0), sigmaX=max(3.0, feather_sigma * 0.9))

    # Smooth fade strictly to 0 inside pure-black exterior so zero fog extends past the glow
    dist_pb = cv2.distanceTransform(ext_pure_black.astype(np.uint8), cv2.DIST_L2, 5)
    a_halo = a_halo * (1.0 - smoothstep(0.0, max(10.0, feather_sigma * 2.0), dist_pb))

    # 3. Combine solid interior (with gentle 1.5px antialias) + silky soft vignette halo
    solid_soft = cv2.GaussianBlur(solid_with_outlines.astype(np.float32), (0, 0), sigmaX=1.5)
    solid_soft = np.where(solid_interior, 1.0, solid_soft)
    alpha_sm = np.maximum(solid_soft, a_halo)
    alpha_sm = np.where(alpha_sm < 0.012, 0.0, alpha_sm)

    alpha = (
        cv2.resize(alpha_sm, (w, h), interpolation=cv2.INTER_CUBIC)
        if work_s < 1.0
        else alpha_sm
    )
    alpha = np.clip(alpha, 0.0, 1.0)
    alpha[alpha < 0.012] = 0.0

    # Measure tight visual bounding box using alpha > 0.03 (includes soft glow without empty tail)
    ys, xs = np.where(alpha > 0.03)
    if len(xs) == 0:
        raise RuntimeError("No visible foreground found in dark-vignette mode.")
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1

    # Add small padding if available so ultra-faint feather tail (0.012..0.03) doesn't clip sharply
    pad_l = min(x0, 16)
    pad_r = min(w - x1, 16)
    pad_t = min(y0, 16)
    pad_b = min(h - y1, 16)
    cx0, cx1 = x0 - pad_l, x1 + pad_r
    cy0, cy1 = y0 - pad_t, y1 + pad_b

    rgb_c = rgb[cy0:cy1, cx0:cx1]
    a_c = alpha[cy0:cy1, cx0:cx1]
    ch, cw = a_c.shape

    tw, th, ox, oy = compute_layout(
        cw,
        ch,
        canvas_w,
        canvas_h,
        margin_x,
        margin_top,
        margin_bottom_min,
        align_y=align_y,
        aspect_y_scale=aspect_y_scale,
    )
    interp = cv2.INTER_LANCZOS4 if tw >= cw else cv2.INTER_AREA
    rgb_up = cv2.resize(rgb_c, (tw, th), interpolation=interp)
    if sharpen > 0:
        blur = cv2.GaussianBlur(rgb_up, (0, 0), sigmaX=1.2)
        rgb_up = np.clip(rgb_up + sharpen * (rgb_up - blur), 0.0, 255.0)
    a_up = cv2.resize(a_c, (tw, th), interpolation=cv2.INTER_CUBIC if tw >= cw else cv2.INTER_AREA)
    a_up = np.clip(a_up, 0.0, 1.0)
    a_up[a_up < 0.012] = 0.0

    rgb_u8 = np.clip(np.round(rgb_up), 0, 255).astype(np.uint8)
    alpha_u8 = np.clip(np.round(a_up * 255.0), 0, 255).astype(np.uint8)
    rgb_u8[alpha_u8 == 0] = 0

    canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
    canvas[oy : oy + th, ox : ox + tw, :3] = rgb_u8
    canvas[oy : oy + th, ox : ox + tw, 3] = alpha_u8

    meta = {
        "mode": "dark-vignette",
        "lit_thresh": lit_thresh,
        "black_cut": black_cut,
        "feather_sigma": feather_sigma,
    }
    return canvas, meta


def extract_reframe_mode(
    rgba: np.ndarray,
    canvas_w: int,
    canvas_h: int,
    margin_x: int,
    margin_top: int,
    margin_bottom_min: int,
    align_y: str,
    aspect_y_scale: float,
    min_dust_area: int,
    clean_haze: bool,
) -> Tuple[np.ndarray, dict]:
    """Reframe an existing transparent RGBA PNG cleanly onto the POD print canvas."""
    a = rgba[:, :, 3].astype(np.float32) / 255.0
    rgb = rgba[:, :, :3].astype(np.float32)

    if clean_haze:
        a = smoothstep(0.15, 0.45, a)

    ys, xs = np.where(a > 0.05)
    if len(xs) == 0:
        raise RuntimeError("Input RGBA image is completely transparent.")
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    rgb_c = rgb[y0:y1, x0:x1]
    a_c = a[y0:y1, x0:x1]
    ch, cw = a_c.shape

    tw, th, ox, oy = compute_layout(
        cw,
        ch,
        canvas_w,
        canvas_h,
        margin_x,
        margin_top,
        margin_bottom_min,
        align_y=align_y,
        aspect_y_scale=aspect_y_scale,
    )
    interp = cv2.INTER_LANCZOS4 if tw >= cw else cv2.INTER_AREA
    rgb_up = cv2.resize(rgb_c, (tw, th), interpolation=interp)
    a_up = cv2.resize(a_c, (tw, th), interpolation=cv2.INTER_CUBIC if tw >= cw else cv2.INTER_AREA)
    if clean_haze:
        a_up = smoothstep(0.35, 0.60, a_up)
    a_up, rem = clean_dust_alpha(a_up, min_area=min_dust_area)

    rgb_u8 = np.clip(np.round(rgb_up), 0, 255).astype(np.uint8)
    alpha_u8 = np.clip(np.round(a_up * 255.0), 0, 255).astype(np.uint8)
    rgb_u8[alpha_u8 == 0] = 0

    canvas = np.zeros((canvas_h, canvas_w, 4), dtype=np.uint8)
    canvas[oy : oy + th, ox : ox + tw, :3] = rgb_u8
    canvas[oy : oy + th, ox : ox + tw, 3] = alpha_u8
    return canvas, {"mode": "reframe", "dust_removed": rem}


def unify_flat_single_color_components(
    canvas: np.ndarray,
    flat_tol_p90: float = 18.0,
    flat_tol_p98: float = 34.0,
    group_merge_dist: float = 18.0,
    min_area: int = 120,
) -> Tuple[np.ndarray, dict]:
    """
    Photoshop 'Lock Transparency + Uniform Fill' equivalent for standalone single-color
    text letters and flat single-color icons inside multi-color designs.

    Detects every connected component (on alpha > 0) whose opaque interior core is a single
    uniform color (p90 distance from median < flat_tol_p90 and p98 < flat_tol_p98), groups
    components sharing the same color (e.g., all letters of 'OFF TO TEACH PE') into one
    exact shared RGB hex, and fills 100% of their RGB pixels (including anti-aliased edges)
    with that single pure color while preserving the exact smooth alpha channel untouched.
    Multi-color, outlined, or shaded artwork components are completely untouched.
    """
    out = canvas.copy()
    a = out[:, :, 3]
    rgb = out[:, :, :3].astype(np.float32)

    num, labels, stats, _ = cv2.connectedComponentsWithStats(
        (a > 0).astype(np.uint8), connectivity=8
    )
    if num <= 1:
        return out, {"enabled": True, "unified_components": 0, "color_groups": []}

    flat_items = []
    for i in range(1, num):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        x = int(stats[i, cv2.CC_STAT_LEFT])
        y = int(stats[i, cv2.CC_STAT_TOP])
        w = int(stats[i, cv2.CC_STAT_WIDTH])
        h = int(stats[i, cv2.CC_STAT_HEIGHT])

        sub_lbl = labels[y : y + h, x : x + w] == i
        sub_opaque = (sub_lbl & (a[y : y + h, x : x + w] >= 250)).astype(np.uint8)
        if int(sub_opaque.sum()) < max(30, min_area // 4):
            continue

        # Sample strictly from eroded interior core away from chroma/antialias borders
        er = cv2.erode(
            sub_opaque, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
        ) > 0
        if int(er.sum()) < 40:
            er = cv2.erode(
                sub_opaque, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            ) > 0
        if int(er.sum()) < 20:
            er = sub_opaque > 0

        core = rgb[y : y + h, x : x + w][er]
        med = np.median(core, axis=0)
        d = np.linalg.norm(core - med[None, :], axis=1)
        p90 = float(np.percentile(d, 90))
        p98 = float(np.percentile(d, 98))

        if p90 < flat_tol_p90 and p98 < flat_tol_p98:
            flat_items.append(
                {
                    "id": i,
                    "box": (x, y, w, h),
                    "core_count": int(er.sum()),
                    "med": med,
                    "sample_core": core if len(core) <= 4000 else core[:: max(1, len(core) // 4000)],
                }
            )

    if not flat_items:
        return out, {"enabled": True, "unified_components": 0, "color_groups": []}

    # Cluster flat components sharing the same color (so all letters of a word get the EXACT same hex)
    groups: List[List[dict]] = []
    for item in flat_items:
        placed = False
        for g in groups:
            g_med = np.mean([it["med"] for it in g], axis=0)
            if float(np.linalg.norm(item["med"] - g_med)) <= group_merge_dist:
                g.append(item)
                placed = True
                break
        if not placed:
            groups.append([item])

    group_reports = []
    for g in groups:
        all_core = np.concatenate([it["sample_core"] for it in g], axis=0)
        shared_rgb = np.clip(np.round(np.median(all_core, axis=0)), 0, 255).astype(np.uint8)
        for it in g:
            x, y, w, h = it["box"]
            sub_mask = labels[y : y + h, x : x + w] == it["id"]
            out[y : y + h, x : x + w, :3][sub_mask] = shared_rgb
        group_reports.append(
            {
                "hex": "#%02X%02X%02X" % (int(shared_rgb[0]), int(shared_rgb[1]), int(shared_rgb[2])),
                "rgb": [int(shared_rgb[0]), int(shared_rgb[1]), int(shared_rgb[2])],
                "components_count": len(g),
            }
        )

    return out, {
        "enabled": True,
        "unified_components": len(flat_items),
        "color_groups": group_reports,
    }


def composite_on_bg(rgba: np.ndarray, bg_rgb: List[int]) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    bg = np.array(bg_rgb, dtype=np.float32)[None, None, :]
    return np.clip(rgba[:, :, :3].astype(np.float32) * a + bg * (1.0 - a), 0, 255).astype(
        np.uint8
    )


def save_preview(canvas: np.ndarray, preview_path: str):
    h, w = canvas.shape[:2]
    scale = min(900.0 / w, 1020.0 / h)
    pw, ph = int(round(w * scale)), int(round(h * scale))
    small = cv2.resize(canvas, (pw, ph), interpolation=cv2.INTER_AREA)

    # Checkerboard
    cb = np.zeros((ph, pw, 3), dtype=np.uint8)
    tile = 20
    for r in range(0, ph, tile):
        for c in range(0, pw, tile):
            val = 232 if ((r // tile + c // tile) % 2 == 0) else 204
            cb[r : r + tile, c : c + tile] = val
    a_s = small[:, :, 3:4].astype(np.float32) / 255.0
    prev_cb = np.clip(
        small[:, :, :3].astype(np.float32) * a_s + cb.astype(np.float32) * (1.0 - a_s),
        0,
        255,
    ).astype(np.uint8)
    prev_dark = composite_on_bg(small, [49, 49, 49])
    os.makedirs(os.path.dirname(os.path.abspath(preview_path)), exist_ok=True)
    Image.fromarray(np.hstack([prev_dark, prev_cb])).save(preview_path)


def main():
    p = argparse.ArgumentParser(description="POD Print File Extractor & Layout Engine")
    p.add_argument("--input", required=True, help="Flat 2D graphic or transparent PNG path")
    p.add_argument("--output", required=True, help="Output 300 DPI transparent PNG path")
    p.add_argument("--preview", help="Optional side-by-side dark & checkerboard preview PNG")
    p.add_argument(
        "--mode",
        choices=["spot", "dark-vignette", "color", "reframe"],
        default="spot",
        help=(
            "Extraction mode (spot=1-3 flat colors vector-sharp, dark-vignette=soft lamp glow/dark "
            "shirt vignette on #000000, color=full-color crisp matte, reframe=already RGBA)"
        ),
    )
    p.add_argument(
        "--upscayl",
        default="none",
        help=(
            "Optional local Upscayl AI 4x super-resolution model before extraction/layout "
            "('auto', 'ultrasharp-4x', 'digital-art-4x', 'upscayl-standard-4x', 'high-fidelity-4x', or 'none')"
        ),
    )
    p.add_argument(
        "--upscayl-scale",
        type=int,
        default=4,
        choices=[2, 3, 4],
        help="Upscayl AI output scale factor (default 4)",
    )
    p.add_argument(
        "--upscayl-gpu",
        default="0",
        help="Vulkan GPU ID for Upscayl CLI (default '0' = primary discrete GPU, e.g. RTX 4070 SUPER)",
    )
    p.add_argument(
        "--no-upscayl-tta",
        action="store_true",
        help="Disable Upscayl TTA (-x) 8-orientation max-sharpness mode (TTA is ON by default for best quality)",
    )
    p.add_argument(
        "--upscayl-threads",
        default="2:4:2",
        help="Upscayl load:proc:save thread count (default '2:4:2')",
    )
    p.add_argument(
        "--png-compress",
        type=int,
        default=3,
        choices=range(0, 10),
        help="Lossless PNG compression level 0-9 (default 3 = fast & compact; 9 = smallest/slowest)",
    )
    p.add_argument(
        "--no-unify-flat-color",
        action="store_true",
        help=(
            "Disable automatic Lock-Transparency uniform color fill for standalone single-color "
            "text letters/icons (enabled by default in color/dark-vignette/reframe modes)"
        ),
    )
    p.add_argument(
        "--flat-color-tol",
        type=float,
        default=18.0,
        help="Max interior RGB p90 spread to qualify a standalone letter/shape as single-color (default 18.0)",
    )
    p.add_argument(
        "--lit-thresh",
        type=float,
        default=20.0,
        help="[dark-vignette mode] Intensity threshold separating solid foreground from dark vignette (default 20.0)",
    )
    p.add_argument(
        "--black-cut",
        type=float,
        default=3.5,
        help="[dark-vignette mode] Pure black background cutoff intensity (default 3.5)",
    )
    p.add_argument(
        "--feather-sigma",
        type=float,
        default=7.5,
        help="[dark-vignette mode] Soft atmospheric glow feather radius at 1K mask scale (default 7.5)",
    )
    p.add_argument("--width", type=int, default=4500, help="Print canvas width px (default 4500)")
    p.add_argument("--height", type=int, default=5100, help="Print canvas height px (default 5100)")
    p.add_argument("--dpi", type=int, default=300, help="Print DPI metadata (default 300)")
    p.add_argument(
        "--margin-x",
        type=int,
        default=25,
        help="Tight left & right margin px (default 25 -> 4450px width on 4500px canvas)",
    )
    p.add_argument(
        "--margin-top",
        type=int,
        default=30,
        help="Tight top margin px (default 30 -> top-aligned POD standard)",
    )
    p.add_argument(
        "--margin-bottom-min",
        type=int,
        default=30,
        help="Minimum bottom margin floor px for tall designs (default 30)",
    )
    p.add_argument(
        "--align-y",
        choices=["top", "center"],
        default="top",
        help="Vertical placement: 'top' (POD standard, bottom open by aspect ratio) or 'center'",
    )
    p.add_argument(
        "--aspect-y-scale",
        type=float,
        default=1.0,
        help="Optional vertical proportion adjustment (default 1.0; e.g. 1.05 to match slightly taller mockup)",
    )
    p.add_argument(
        "--num-colors",
        type=int,
        default=2,
        help="[spot mode] Number of spot ink colors to auto-detect if --src-colors not given",
    )
    p.add_argument(
        "--src-colors",
        help="[spot mode] Comma-separated hex colors in source image, top-layer first (e.g. '#D4503B,#7CA3A1')",
    )
    p.add_argument(
        "--out-colors",
        help="[spot mode] Optional comma-separated exact output print hex colors (e.g. '#D4523D,#7EA5A3')",
    )
    p.add_argument(
        "--bg-color",
        help="Optional explicit background hex color (auto-detected from 4 corners if omitted)",
    )
    p.add_argument(
        "--bg-tol",
        type=float,
        default=42.0,
        help="[color mode] RGB Euclidean distance threshold from background (default 42.0)",
    )
    p.add_argument(
        "--keep-interior",
        action="store_true",
        help="[color mode] Only knock out exterior background connected to borders (preserve interior fills matching bg)",
    )
    p.add_argument(
        "--sharpen",
        type=float,
        default=0.35,
        help="[color mode] Light unsharp mask amount after upscale (default 0.35)",
    )
    p.add_argument(
        "--clean-haze",
        action="store_true",
        help="[reframe mode] Tighten low-alpha edge haze for DTG/DTF safety",
    )
    p.add_argument(
        "--min-dust-area",
        type=int,
        default=30,
        help="Minimum connected component pixel area to keep at output resolution (default 30)",
    )
    args = p.parse_args()

    input_path = args.input
    upscayl_meta = {"enabled": False}
    tmp_upscayl_dir = None

    if args.upscayl and args.upscayl.lower() != "none":
        if args.mode == "reframe":
            # Upscayl operates cleanly on RGB; skip for already-RGBA reframe unless user passes RGB
            pass
        else:
            upscayled_path, upscayl_meta = run_upscayl_4x(
                input_path=input_path,
                model_name=args.upscayl,
                scale=args.upscayl_scale,
                gpu_id=args.upscayl_gpu,
                tta=(not args.no_upscayl_tta),
                threads=args.upscayl_threads,
            )
            input_path = upscayled_path
            tmp_upscayl_dir = os.path.dirname(upscayled_path)

    try:
        pil_img = Image.open(input_path)

        if args.mode == "reframe":
            rgba = np.array(pil_img.convert("RGBA"))
            canvas, meta = extract_reframe_mode(
                rgba=rgba,
                canvas_w=args.width,
                canvas_h=args.height,
                margin_x=args.margin_x,
                margin_top=args.margin_top,
                margin_bottom_min=args.margin_bottom_min,
                align_y=args.align_y,
                aspect_y_scale=args.aspect_y_scale,
                min_dust_area=args.min_dust_area,
                clean_haze=args.clean_haze,
            )
        elif args.mode == "dark-vignette":
            rgb = np.array(pil_img.convert("RGB")).astype(np.float32)
            # When Upscayl 4x already sharpened the image, default extra unsharp mask to 0 unless explicitly raised
            eff_sharpen = args.sharpen if (not upscayl_meta["enabled"]) else 0.0
            canvas, meta = extract_dark_vignette_mode(
                rgb=rgb,
                canvas_w=args.width,
                canvas_h=args.height,
                margin_x=args.margin_x,
                margin_top=args.margin_top,
                margin_bottom_min=args.margin_bottom_min,
                align_y=args.align_y,
                aspect_y_scale=args.aspect_y_scale,
                lit_thresh=args.lit_thresh,
                black_cut=args.black_cut,
                feather_sigma=args.feather_sigma,
                sharpen=eff_sharpen,
            )
        else:
            rgb = np.array(pil_img.convert("RGB")).astype(np.float32)
            bg = parse_hex_color(args.bg_color) if args.bg_color else detect_corner_bg(rgb)
            if args.mode == "spot":
                src_cols = (
                    [parse_hex_color(c) for c in args.src_colors.split(",")]
                    if args.src_colors
                    else None
                )
                out_cols = (
                    [parse_hex_color(c) for c in args.out_colors.split(",")]
                    if args.out_colors
                    else None
                )
                canvas, meta = extract_spot_mode(
                    rgb=rgb,
                    bg=bg,
                    spot_colors_src=src_cols,
                    spot_colors_out=out_cols,
                    num_colors=args.num_colors,
                    canvas_w=args.width,
                    canvas_h=args.height,
                    margin_x=args.margin_x,
                    margin_top=args.margin_top,
                    margin_bottom_min=args.margin_bottom_min,
                    align_y=args.align_y,
                    aspect_y_scale=args.aspect_y_scale,
                    min_dust_area=args.min_dust_area,
                )
            else:
                canvas, meta = extract_color_mode(
                    rgb=rgb,
                    bg=bg,
                    bg_tol=args.bg_tol,
                    keep_interior=args.keep_interior,
                    canvas_w=args.width,
                    canvas_h=args.height,
                    margin_x=args.margin_x,
                    margin_top=args.margin_top,
                    margin_bottom_min=args.margin_bottom_min,
                    align_y=args.align_y,
                    aspect_y_scale=args.aspect_y_scale,
                    min_dust_area=args.min_dust_area,
                    sharpen=0.0 if upscayl_meta["enabled"] else args.sharpen,
                )
        meta["upscayl"] = upscayl_meta
        if (not args.no_unify_flat_color) and args.mode in ("color", "dark-vignette", "reframe"):
            canvas, unify_meta = unify_flat_single_color_components(
                canvas, flat_tol_p90=args.flat_color_tol
            )
            meta["flat_color_unify"] = unify_meta
        else:
            meta["flat_color_unify"] = {"enabled": False}
    finally:
        if tmp_upscayl_dir and os.path.isdir(tmp_upscayl_dir):
            shutil.rmtree(tmp_upscayl_dir, ignore_errors=True)

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    Image.fromarray(canvas, mode="RGBA").save(
        args.output, dpi=(args.dpi, args.dpi), compress_level=args.png_compress
    )

    if args.preview:
        save_preview(canvas, args.preview)

    # Re-open to verify exact saved metadata & alpha stats
    ver = Image.open(args.output)
    ver_arr = np.array(ver)
    a_ch = ver_arr[:, :, 3]
    ys, xs = np.where(a_ch > 0)
    report = {
        "output_file": os.path.abspath(args.output),
        "preview_file": os.path.abspath(args.preview) if args.preview else None,
        "size_px": list(ver.size),
        "mode": ver.mode,
        "dpi": [round(v, 2) for v in ver.info.get("dpi", (0, 0))],
        "file_size_kb": round(os.path.getsize(args.output) / 1024.0, 1),
        "artwork_bbox_px": {
            "x0": int(xs.min()),
            "y0": int(ys.min()),
            "x1": int(xs.max()),
            "y1": int(ys.max()),
            "width": int(xs.max() - xs.min() + 1),
            "height": int(ys.max() - ys.min() + 1),
            "aspect_wh": round((xs.max() - xs.min() + 1) / float(ys.max() - ys.min() + 1), 4),
        },
        "margins_px": {
            "left": int(xs.min()),
            "right": int(ver.size[0] - 1 - xs.max()),
            "top": int(ys.min()),
            "bottom": int(ver.size[1] - 1 - ys.max()),
        },
        "alpha_stats_pct": {
            "transparent_0": round(float((a_ch == 0).mean() * 100.0), 2),
            "opaque_255": round(float((a_ch == 255).mean() * 100.0), 2),
            "antialiased_edge": round(float(((a_ch > 0) & (a_ch < 255)).mean() * 100.0), 2),
        },
        "extraction_meta": meta,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
