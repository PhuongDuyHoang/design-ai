---
name: pod-design-extractor
description: >-
  Extract print-ready transparent PNG t-shirt / apparel graphics from mockup photos
  or reframe existing transparent designs to exact POD print dimensions (default
  4500 x 5100 px @ 300 DPI) using the Max-Width Top-Aligned Print Layout Standard.
  Activate whenever the user uploads a shirt/sweatshirt/hoodie mockup and asks to
  extract the design ("tách design", "tách hình in áo", "tạo file in áo",
  "xuất file in 4500x5100", "extract t-shirt graphic", "print-ready PNG").
---

# POD Design Extractor & Print-File Studio

Workspace chính thức: `C:/Users/phuon/OneDrive/Desktop/Work AI/design`

## Chuẩn Bố Cục File In Áo (BẮT BUỘC — Không Tự Ý Đổi)

Mọi file in áo xuất ra **PHẢI** tuân thủ chính xác bố cục chuẩn POD sau đây (trừ khi người dùng yêu cầu khác):

1. **Khổ in mặc định:** `4500 × 5100 px`, `PNG RGBA` (nền trong suốt 100%), **`300 DPI`** (15 × 17 inch). Hỗ trợ đổi `--width` / `--height` khi người dùng chỉ định (xem [print-specs.md](./references/print-specs.md)).
2. **To nhất theo chiều ngang (Max-Width):** Cách mép trái và mép phải **chỉ `25 px` mỗi bên** (`--margin-x 25`, tức vùng hình in chiếm **`4450 px` = 98.9%** bề ngang khổ in, căn giữa ngang tuyệt đối).
3. **Sát mép trên (Top-Aligned):** Cách mép trên **chỉ `30 px`** (`--margin-top 30`, `--align-y top`).
4. **Khoảng trống phía dưới tự nhiên theo tỷ lệ design:** Không tự kéo giãn chiều cao làm méo hình; phần dưới tự hở bao nhiêu tùy đúng tỷ lệ tự nhiên của design. (Chỉ khi design quá cao hẹp chạm đáy mới tự co theo chiều cao với lề đáy tối thiểu `30 px`).
5. **Chuẩn sạch cho in DTG / DTF / Lụa:**
   - Không còn nếp nhăn vải, chất liệu áo, ánh sáng đổ bóng, hay viền halo đen/trắng.
   - Độ sắc nét cao ở 300 DPI; viền khử răng cưa gọn (`antialiased_edge` thấp, không có bụi mờ low-alpha gây vầng lót trắng DTG/DTF).
   - **Tô đồng đều 1 màu cho chữ / khối đơn sắc (Lock Transparency Fill):** Mọi chữ cái đứng độc lập hoặc chi tiết phẳng 1 màu (như chữ trắng `OFF TO TEACH PE`, giọt nước, ngôi sao đơn sắc...) **PHẢI** được tự động lấy màu lõi chuẩn và tô đồng nhất 100% toàn bộ pixel màu (giữ nguyên độ mượt alpha biên) để triệt tiêu hoàn toàn viền xám/ám cạnh và đảm bảo mọi chữ cái trong cùng câu chữ có chung 1 mã HEX duy nhất. (Tự động bật mặc định trong `extract_print_file.py` qua `unify_flat_single_color_components`).

---

## Quy Trình 5 Bước Chuẩn

### Bước 1 — Cắt sát hình in & Phân tích từ ảnh mockup gốc
- Nếu đầu vào là **ảnh mockup chụp áo** (chưa tách nền):
  1. Đọc ảnh bằng `read_file`, xác định vùng chữ/hình in trên áo, loại loại design (`spot` 1–3 màu phẳng vs `color` nhiều màu/vintage/đổ bóng), và kiểm tra chính tả từng chữ.
  2. Chạy `crop_mockup.py` để cắt sát vùng hình in (loại bỏ người mẫu, phông nền, watermark) và đo màu mực + tỷ lệ khung `W/H`:
     ```powershell
     python "C:/Users/phuon/OneDrive/Desktop/Work AI/design/scripts/crop_mockup.py" --image "<MOCKUP_PATH>" --out "<SCRATCH_CROP_PNG>" --box <x0,y0,x1,y1>
     ```
  3. Đọc `<SCRATCH_CROP_PNG>` bằng `read_file` để soi chi tiết từng nét chữ, nét vẽ, độ dày nét.
- Nếu đầu vào **đã là PNG nền trong suốt** và chỉ cần chỉnh khổ/căn lề chuẩn POD → nhảy thẳng sang **Bước 3** với `--mode reframe`.

### Bước 2 — Tái tạo bản phẳng 2D sạch qua `image-generator`
Phóng subagent `image-generator` dùng `<SCRATCH_CROP_PNG>` làm tham chiếu:
- **Chọn màu nền tách chuẩn theo đúng bản chất design** (xem bảng chi tiết tại [print-specs.md](./references/print-specs.md)):
  - **Design in áo tối có hiệu ứng ánh sáng/đèn chiếu mờ, bóng đổ mềm, vignette hòa vào nền áo tối** (như tranh minh họa tối, vintage dark-tee, đèn neon/lửa/khói) → **BẮT BUỘC đặt trên nền đen tuyền `#000000`** đồng nhất 100%, **GIỮ NGUYÊN phần vầng sáng/bóng mờ hòa tự nhiên vào nền `#000000`** ở viền ngoài (tuyệt đối KHÔNG cắt cứng bằng nền hồng `#FF00FF` làm mất hồn ánh sáng!).
  - **Design 1–3 màu phẳng sáng/trung tính/trắng** (không có mực đen) → đặt trên nền **đen tuyền `#000000`**.
  - **Design mực đen/xanh đen cho áo sáng** (không có chi tiết trắng ở biên) → đặt trên nền **trắng tinh `#FFFFFF`**.
  - **Design sticker/cartoon viền cứng có CẢ đen lẫn trắng và KHÔNG có hiệu ứng mờ nền tối** → đặt trên nền **xanh lá thuần `#00FF00`** (hoặc hồng `#FF00FF` nếu hình có màu xanh lá).
- **Yêu cầu bắt buộc trong prompt gửi `image-generator`:**
  - Giữ **100% nguyên bản** bố cục, kiểu chữ, chính tả từng từ, hình minh họa, nét viền mực đen đậm sắc nét và hiệu ứng ánh sáng/bóng đổ mờ (nếu có) từ `<SCRATCH_CROP_PNG>`.
  - Làm phẳng 2D hoàn toàn: **KHÔNG** vải áo, **KHÔNG** nếp nhăn, **KHÔNG** bề mặt vải xám charcoal, **KHÔNG** mockup, **KHÔNG** watermark.
  - Chừa lề nền trơn đều ~8–12% cả 4 cạnh (hoàn toàn sạch `#000000` với ảnh dark-vignette) để không bị cắt mất chi tiết hoặc chạm biên.
- Khi `image-generator` xong, **bắt buộc dùng `read_file` kiểm tra kỹ** chính tả, ánh sáng mờ, tỷ lệ, và mọi chi tiết so với `<SCRATCH_CROP_PNG>`. Nếu lệch chữ, sai nét hoặc mất hiệu ứng ánh sáng → gửi lại sửa ngay trước khi qua Bước 3.

### Bước 3 — Làm nét AI 4× (Upscayl), tách nền & Dàn trang chuẩn POD
Chạy `extract_print_file.py` (tích hợp sẵn gọi **Upscayl AI 4×** cục bộ `C:\Program Files\Upscayl\resources\bin\upscayl-bin.exe` qua `--upscayl`) và lưu đầu ra vào `C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/`:

- **Chế độ A — Hình phẳng 1–3 màu (`--mode spot`, sắc nét chuẩn vector 300 DPI):**
  ```powershell
  python "C:/Users/phuon/OneDrive/Desktop/Work AI/design/scripts/extract_print_file.py" `
    --input "<FLAT_2D_PATH>" `
    --output "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/<slug>_print_4500x5100.png" `
    --preview "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/preview_dark_and_transparent.png" `
    --mode spot --num-colors <1|2|3> `
    --src-colors "<HEX_TOP_LAYER>,<HEX_BOTTOM_LAYER>" `
    --out-colors "<EXACT_PRINT_HEX_1>,<EXACT_PRINT_HEX_2>" `
    --width 4500 --height 5100 --margin-x 25 --margin-top 30 --align-y top
  ```
  *(Lưu ý: màu đầu tiên trong `--src-colors` nằm ở lớp TRÊN cùng — đặt màu chữ nổi/chữ đè lên trước, màu nét vẽ/nền lót sau. Nếu ảnh phẳng bị bè ngang nhẹ so với mockup gốc, truyền thêm `--aspect-y-scale` ví dụ `1.04`–`1.05` để khớp đúng tỷ lệ thật).*

- **Chế độ B — Tranh minh họa áo tối có ánh đèn/vầng mờ vignette (`--mode dark-vignette` + `--upscayl auto`, chuẩn Photoshop + RTX 4070 SUPER TTA 8 hướng):**
  ```powershell
  python "C:/Users/phuon/OneDrive/Desktop/Work AI/design/scripts/extract_print_file.py" `
    --input "<FLAT_2D_ON_PURE_BLACK>" `
    --output "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/<slug>_print_4500x5100.png" `
    --preview "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/preview_dark_and_transparent.png" `
    --mode dark-vignette --upscayl auto `
    --width 4500 --height 5100 --margin-x 25 --margin-top 30 --align-y top
  ```
  *(Mặc định khóa GPU `0` (`--upscayl-gpu 0`, RTX 4070 SUPER), bật chế độ siêu nét 8 hướng **TTA (`-x`)** và `--upscayl auto` tự động ưu tiên **`ultrasharp-4x`** cho mọi tranh có chất liệu/đổ bóng/vintage — chỉ tự chuyển sang **`digital-art-4x`** khi gặp tranh anime/cartoon mảng phẳng hoàn toàn. Vẫn có thể chỉ định cứng `--upscayl ultrasharp-4x` hoặc `--upscayl digital-art-4x` bất kỳ lúc nào).*

- **Chế độ C — Hình nhiều màu viền cứng không vignette (`--mode color` + `--upscayl auto`):**
  ```powershell
  python "C:/Users/phuon/OneDrive/Desktop/Work AI/design/scripts/extract_print_file.py" `
    --input "<FLAT_2D_PATH>" `
    --output "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/<slug>_print_4500x5100.png" `
    --preview "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/preview_dark_and_transparent.png" `
    --mode color --upscayl auto --bg-tol 42 `
    --width 4500 --height 5100 --margin-x 25 --margin-top 30 --align-y top
  ```
  *(Thêm `--keep-interior` nếu muốn giữ lại vùng bên trong trùng màu nền thay vì đục thủng).*

- **Chế độ D — Chỉnh lại khổ & căn lề cho PNG đã tách nền (`--mode reframe`):**
  ```powershell
  python "C:/Users/phuon/OneDrive/Desktop/Work AI/design/scripts/extract_print_file.py" `
    --input "<TRANSPARENT_PNG>" `
    --output "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/<slug>_print_4500x5100.png" `
    --preview "C:/Users/phuon/OneDrive/Desktop/Work AI/design/outputs/<slug>/preview_dark_and_transparent.png" `
    --mode reframe --clean-haze `
    --width 4500 --height 5100 --margin-x 25 --margin-top 30 --align-y top
  ```

### Bước 4 — Kiểm tra chất lượng trực quan (QA BẮT BUỘC)
1. Kiểm tra JSON report từ script:
   - `size_px`: đúng `[4500, 5100]` (hoặc kích thước người dùng yêu cầu)
   - `dpi`: `[300.0, 300.0]`
   - `margins_px`: `left` ≈ `25`, `right` ≈ `25` (hoặc `25–45` với viền mờ `dark-vignette`), `top` ≈ `30`, `bottom` tự nhiên theo tỷ lệ hình
   - `extraction_meta.upscayl.enabled`: `true` đối với thiết kế nhiều màu (`dark-vignette` / `color`)
   - `extraction_meta.flat_color_unify`: kiểm tra các chữ/khối đơn sắc đã được gộp và tô đồng nhất 1 mã HEX chuẩn (không còn viền xám mờ quanh chữ trắng/màu đơn).
   - `alpha_stats_pct.antialiased_edge`: `< 1.5%` với `spot`, `< 3%` với `color` viền cứng, hoặc `8–25%` chuyển mượt tự nhiên với `dark-vignette`
2. Mở `preview_dark_and_transparent.png` bằng `read_file` và kiểm tra crop 1:1 ở độ phân giải thật:
   - Với `dark-vignette`: vầng sáng mờ hòa mượt vào nền áo tối `#313131`, không bị cắt cứng, không bị đục thủng vùng mực đen bên trong, nét mực sắc căng từ Upscayl 4×.
   - Với `spot` / `color`: không có viền halo đen/trắng/tím thừa trên cả nền tối lẫn nền ca-rô.
   - Bố cục sát 2 bên, sát mép trên, phần dưới thoáng tự nhiên, không bị cắt mất nét nào.

### Bước 5 — Bàn giao file cho người dùng
Trả về đường dẫn clickable (`file:///...`) của:
1. File PNG in áo chính (`<slug>_print_4500x5100.png`)
2. File ảnh xem trước (`preview_dark_and_transparent.png`)
Kèm tóm tắt ngắn gọn kích thước, DPI, lề thực tế (`left/right/top/bottom`), và mã màu chính.
