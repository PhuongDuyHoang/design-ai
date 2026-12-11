# POD Print File Specifications & Extraction Reference

## 1. Standard POD Print Canvas Sizes (@ 300 DPI, RGBA Transparent PNG)

| Use Case / Platform | Width × Height (px) | Physical Size (300 DPI) | Default Margins (`--margin-x` / `--margin-top`) |
| :--- | :--- | :--- | :--- |
| **Default Standard Tee (Back / Front)** | `4500 × 5100` | `15" × 17"` | `25 px` left/right, `30 px` top, bottom auto |
| **Merch by Amazon / Printify Large** | `4500 × 5400` | `15" × 18"` | `25 px` left/right, `30 px` top, bottom auto |
| **Hoodie / Sweatshirt Front** | `4200 × 4800` | `14" × 16"` | `25 px` left/right, `30 px` top, bottom auto |
| **Comfort Colors Standard Front** | `4500 × 5100` | `15" × 17"` | `25 px` left/right, `30 px` top, bottom auto |
| **Left Chest / Pocket Print** | `1200 × 1200` | `4" × 4"` | `20 px` left/right, `20 px` top, bottom auto |

---

## 2. Layout Placement Standard (User Golden Rule)

- **Horizontal (`X`)**: Scale artwork as large as possible inside the print width, leaving only **`25 px`** (`~0.55%`) breathing room on the left and **`25 px`** on the right (centered horizontally: `artwork_width = canvas_w - 50`).
- **Vertical (`Y`)**: Place tight to the top edge with only **`30 px`** (`~0.59%`) breathing room (`--margin-top 30 --align-y top`).
- **Bottom Space**: Leave open naturally according to the artwork's aspect ratio (`canvas_h - 30 - artwork_height`). Never stretch vertically to force-fill the bottom.
- **Exception (Very Tall Designs)**: If `artwork_height > canvas_h - 60`, automatically scale by height (`artwork_height = canvas_h - 60`, `top = 30`, `bottom = 30`) and center horizontally.

---

## 3. Background Color Matrix for `image-generator` Flat 2D Extraction

Choose the solid flat background that maximizes color distance from EVERY ink color in the design:

| Artwork Ink Palette & Style | Background to Request in `image-generator` | Recommended Script Command |
| :--- | :--- | :--- |
| 1–3 flat bright/medium/pastel/white inks (no pure black ink) | Pure Black `#000000` | `--mode spot` |
| 1–3 flat dark/black/navy inks (no pure white ink) | Pure White `#FFFFFF` | `--mode spot` |
| **Dark-shirt illustration with soft lamp glow / atmospheric vignette fade** (even WITH black suits/outlines & white highlights!) | **Pure Pitch Black `#000000`** (keep natural soft glow fading smoothly into `#000000`!) | **`--mode dark-vignette --upscayl ultrasharp-4x`** |
| Multi-color / shaded / watercolor for **light shirts** (crisp or no pure white edge) | Pure White `#FFFFFF` | `--mode color --upscayl ultrasharp-4x` |
| Hard-edged sticker/cartoon with **BOTH black AND white** inks (no soft dark vignette, no neon green) | Chroma Green `#00FF00` | `--mode color --upscayl digital-art-4x --bg-tol 70` |
| Hard-edged sticker/cartoon with black, white, AND green (no soft dark vignette) | Chroma Magenta `#FF00FF` | `--mode color --upscayl digital-art-4x` (+ magenta spill matte) |

### Local Upscayl AI 4× Models (`C:\Program Files\Upscayl\resources\models`)
- **`ultrasharp-4x`** (Default for vintage/textured/painterly illustrations): Razor-sharp ink outlines while preserving rich painterly texture.
- **`digital-art-4x`** (Best for clean anime/cartoon/flat-shaded digital graphics): Ultra-smooth gradients with super crisp vector-like outlines.
- **`upscayl-standard-4x` / `high-fidelity-4x`**: Balanced general-purpose 4× super-resolution.

---

## 4. `image-generator` Prompt Checklist

Always include these constraints when delegating flat 2D extraction:
1. Reference the exact cropped path (`<SCRATCH_CROP_PNG>`), never the full uncropped photo with car/model/watermark.
2. Specify exact spelling of every text line verbatim (case, punctuation, script vs bold display).
3. Explicitly specify hollow vs filled regions (e.g., *"hollow line-art outlines showing the pure `#000000` background inside the body — NO solid fill"*).
4. Explicitly ban mockup artifacts: *"Completely flat 2D vector-style graphic only — NO t-shirt, NO fabric texture, NO wrinkles, NO folds, NO perspective warp, NO lighting shadows, NO gradients (for spot designs), NO watermarks."*
5. Request `~7%` uniform solid margin on all 4 edges so zero strokes touch the image border.

---

## 5. DTG / DTF Print-Safety Checklist

Before delivering any file:
- [ ] Exact canvas dimensions (`4500 × 5100 px` or user-requested size)
- [ ] `RGBA` mode with embedded `300 DPI` metadata
- [ ] Transparent pixels strictly have `alpha = 0` and zero stray dust specs
- [ ] Semi-transparent low-alpha haze removed (prevents blurry white underbase ghosting on DTG/DTF printers)
- [ ] Visually inspected on BOTH dark charcoal (`#313131`) AND checkerboard/white backgrounds via `read_file` to guarantee zero black or white halo fringes
- [ ] Standalone single-color text letters / flat icons unified to a single exact ink HEX across 100% of their pixels (Lock-Transparency Fill — zero greyish/muddy edge rim around white or single-color lettering)
- [ ] Spelling and every graphic stroke verified 1:1 against the source crop
