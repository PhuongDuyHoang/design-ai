# POD Design Extraction Workspace (`Work AI/design`)

This workspace is dedicated to extracting print-ready apparel graphics (DTG / DTF / Screen Print) from shirt mockup photos and managing finished print files.

## Default Print File Standard
- **Format**: `PNG RGBA` (100% transparent background), **`300 DPI`**
- **Default Size**: `4500 × 5100 px` (unless the user specifies another size)
- **Layout Rule (Mandatory)**:
  - **Max-width**: `25 px` margin left and `25 px` margin right (`4450 px` artwork width on `4500 px` canvas, horizontally centered)
  - **Top-aligned**: `30 px` margin from top edge
  - **Bottom space**: Open naturally according to the design's aspect ratio (minimum `30 px` floor only if tall design hits bottom)
- **AI 4× Super-Resolution (Mandatory for multi-color illustrations)**: Always invoke local Upscayl CLI on GPU `0` (RTX 4070 SUPER) with 8-pass TTA (`-x`, ON by default) via `--upscayl auto` inside `scripts/extract_print_file.py` (`auto` defaults to `ultrasharp-4x` for vintage/shaded/painterly/textured art and switches to `digital-art-4x` only for strictly flat cel-shaded cartoon/anime art).
- **Dark-Shirt Glow / Vignette Rule**: Whenever the source mockup has moody lamp glow, shadows, or soft vignette fading into a dark shirt, reconstruct on pure `#000000` preserving the soft glow and extract using `--mode dark-vignette --upscayl auto` (never hard-cut with magenta chroma).
- **Single-Color Text / Flat Icon Uniform Fill (Mandatory)**: Any standalone single-color text lettering or flat single-color icon inside a design MUST be automatically filled uniformly with its single exact interior core HEX across 100% of its visible pixels (Photoshop Lock-Transparency Fill, preserving smooth alpha edges) so there is zero muddy/grey edge rim and every letter in the phrase shares the exact same color. This runs automatically by default inside `scripts/extract_print_file.py` (`unify_flat_single_color_components`).
- **Workflow & Scripts**: Always follow `.agents/skills/pod-design-extractor/SKILL.md` and run `scripts/crop_mockup.py` + `scripts/extract_print_file.py`.
- **Outputs**: Save finished print files and previews into `outputs/<design-slug>/`.
