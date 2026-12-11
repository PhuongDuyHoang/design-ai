# POD Design Extraction & Print-File Studio (`design-ai`)

Automated Print-on-Demand (DTG / DTF / Screen Print) graphic extraction workspace for turning apparel mockup photos into razor-sharp, print-ready transparent PNGs at **`4500 × 5100 px @ 300 DPI`**.

## Key Capabilities
- **Max-Width Top-Aligned POD Layout Standard**: `4500 × 5100 px` (`15" × 17"` @ `300 DPI`, `PNG RGBA`), `25 px` left/right margins (`4450 px` artwork width), `30 px` top margin, natural bottom space by aspect ratio.
- **GPU AI 4× Super-Resolution (Upscayl CLI)**: Automatically invokes local `upscayl-bin.exe` on GPU `0` (RTX 4070 SUPER) with 8-pass TTA (`-x`) and `--upscayl auto` (defaults to `ultrasharp-4x`, switches to `digital-art-4x` only for strictly flat cel-shaded cartoon/anime art).
- **4 Extraction Modes (`scripts/extract_print_file.py`)**:
  - `--mode spot`: Linear color unmixing + cubic smoothstep for vector-sharp 1–3 flat color designs.
  - `--mode dark-vignette`: Photoshop-grade soft dark-shirt glow / vignette extraction on `#000000` preserving 100% solid interior blacks & ink outlines while softly feathering atmospheric light fade.
  - `--mode color`: Full-color extraction with automatic VFX chroma spill matting & despill for `#FF00FF` / `#00FF00` backgrounds.
  - `--mode reframe`: Clean layout reframing for already-transparent PNGs.
- **Automatic Single-Color Text / Flat Icon Uniform Fill**: Detects standalone single-color letters and flat icons and applies Photoshop-style Lock-Transparency Fill with their exact shared core HEX (zero grey/muddy edge rim).

## Structure
- `GEMINI.md` — Workspace print standards and mandatory rules.
- `.agents/skills/pod-design-extractor/` — Complete 5-step operational skill (`SKILL.md` + `references/print-specs.md`).
- `scripts/crop_mockup.py` — Mockup graphic cropper and palette analyzer.
- `scripts/extract_print_file.py` — Production POD extractor, Upscayl GPU wrapper, chroma/vignette engine, and layout generator.
- `outputs/` — Finished `4500 × 5100 px @ 300 DPI` print-ready PNGs and dark/checkerboard previews.
