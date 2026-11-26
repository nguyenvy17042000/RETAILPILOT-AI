# RetailPilot AI — Thiết kế Giao diện & Kiến trúc Sản phẩm Thương mại (v1)

- **Ngày:** 2026-11-23
- **Trạng thái:** Sẵn sàng chờ duyệt (đã hoàn tất Builder Check và cập nhật toàn bộ điểm chốt)
- **Phạm vi:** Dự án hoàn chỉnh — thiết kế lại toàn bộ lớp giao diện thương mại, API nền tảng SaaS và luồng vận hành trên lõi tính toán Python hiện có (`retailpilot_ai/src/`).

---

## 1. Mục đích & Bối cảnh (Intent & The Why)

### Khách hàng mục tiêu
Chủ tiệm tạp hóa và cửa hàng bán lẻ hàng hóa nhỏ tại Việt Nam. Họ không phải chuyên viên phân tích dữ liệu, thường vừa bán hàng vừa nhập hàng bằng cả **điện thoại** (đi lấy hàng, nhắn Zalo cho nhà phân phối, xem buổi tối) lẫn **máy tính tại quầy** (xuất file từ KiotViet, Sapo, iPOS).

### Nỗi đau cốt lõi cần giải quyết
Mỗi tuần chủ tiệm cần trả lời nhanh hai câu hỏi sống còn: **nên nhập mặt hàng nào, số lượng bao nhiêu để vừa túi tiền**, nhằm tránh đồng thời hai thiệt hại:
1. **Tồn kho quá nhiều → chôn vốn, cận date, lỗ hàng.**
2. **Hết hàng bán chạy → mất khách sang tiệm kế bên.**

### Vì sao bản hiện tại chưa thể bán
- Toàn bộ lõi xử lý dữ liệu, dự báo và tối ưu nhập hàng trong `retailpilot_ai/src/` đã hoàn chỉnh (71/71 test tự động đạt) và hoàn toàn thuần Python, không phụ thuộc Streamlit.
- Lớp giao diện hiện tại (`retailpilot_ai/app.py`, 3.564 dòng Streamlit) chỉ nhỉnh hơn mức wireframe: bố cục bảng kỹ thuật, thuật ngữ học máy/tối ưu khó hiểu với chủ tiệm, không tối ưu cho điện thoại, không có tài khoản/lưu trữ theo từng cửa hàng, không tách phiếu gửi nhà cung cấp và chưa sẵn sàng thu phí thuê bao.

---

## 2. Mục tiêu, Phi mục tiêu & Tiêu chí Chống thất bại

### Mục tiêu (Goals)
1. **Sẵn sàng bán dạng Web SaaS thu phí theo tháng:** Có trang giới thiệu & bảng giá, đăng ký/đăng nhập theo từng cửa hàng, cô lập dữ liệu hoàn toàn giữa các tiệm, lưu lịch sử nạp file & lịch sử đơn nhập đã chốt, cùng cơ chế kiểm soát gói dùng thử / trả phí.
2. **Trải nghiệm điện thoại và máy tính ngang nhau:** Thiết kế mobile-first kết hợp bố cục desktop chuẩn mực, cài đặt được dạng **PWA** lên màn hình chính điện thoại.
3. **Ngôn ngữ của chủ tiệm, không lộ thuật ngữ kỹ thuật:** Màn hình chính trả lời thẳng *"Tuần này nên nhập gì?"*, *"Sắp hết trong 3 ngày"*, *"Đang ôm vốn 2,4 triệu"*.
4. **Dùng lại 100% lõi Python `retailpilot_ai/src/` (không sửa phá vỡ 71 tests):** Không viết lại thuật toán làm sạch, dự báo hay tối ưu bằng TypeScript; bọc trực tiếp qua lớp adapter trong FastAPI.
5. **Chốt đơn sát thực tế tiệm tạp hóa:** Mặc định nhịp **7 ngày (tuần)** và cho đổi nhanh **7 / 14 / 30 ngày**; chọn 3 mức vốn (*Tiết kiệm / Vừa đủ / Bán mạnh* + ô nhập tự do), chỉnh số lượng từng món, rồi tự tách phiếu theo từng nhà cung cấp để bấm 1 chạm **Copy gửi Zalo**, tải **Excel** hoặc in **PDF**.
6. **Chủ tiệm mới thấy ngay giá trị trong 5 giây:** Đăng ký xong vào thẳng Trang chủ với dữ liệu mẫu tạp hóa (gắn thanh nhắc nổi bật để tải file thật khi sẵn sàng), và khi tải file thật chỉ cần **2 file (Hóa đơn + Tồn kho)** là chạy được ngay.

### Phi mục tiêu cho v1 (Non-Goals)
- **Không** kết nối trực tiếp API live / OAuth / webhook tới KiotViet, Sapo, iPOS trong v1 (chỉ chuẩn bị lớp adapter file xuất & ánh xạ cột, mở đường cho v2).
- **Không** làm chức năng POS thu ngân (tính tiền, quét mã vạch, in hóa đơn lẻ) hay kế toán thuế/hóa đơn điện tử.
- **Không** hỗ trợ luân chuyển hàng đa chi nhánh ERP lớn ở v1 (mỗi tài khoản quản lý 1 cửa hàng chính).
- **Không** xuất bản app native lên App Store / Google Play (dùng Web Responsive + PWA cài đặt được).
- **Không** tích hợp cổng thanh toán tự động trừ thẻ hoặc SMS/ZNS OTP tự động đặt lại mật khẩu ở v1; v1 hỗ trợ VietQR chuyển khoản + kích hoạt/đặt lại mật khẩu qua API quản trị nội bộ bảo vệ bằng mã bí mật (`X-Admin-Key`).
- **Không** lưu dữ liệu giá vốn offline trên trình duyệt khi mất mạng (PWA chỉ cache khung ứng dụng tĩnh để tránh rò rỉ giá vốn trên máy tính/điện thoại dùng chung).

### Tiêu chí chống thất bại (Anti-Goals)
Dự án bị xem là **thất bại** ngay cả khi chạy đúng kỹ thuật nếu:
- Giao diện mang dấu vết "AI slop" hoặc "web demo": nền gradient, đổ bóng phát sáng (glow), chữ gradient, emoji làm icon, nhãn viết hoa giãn chữ, huy hiệu `"New ✨"`.
- Để lọt thuật ngữ kỹ thuật (`OR-Tools MIP`, `Safe Greedy`, `walk-forward`, `WAPE`, `MAPE`, `P90`, `FIFO`, `PurchaseContext`, `"ở sidebar"`) ra màn hình chính hoặc câu trả lời Trợ lý AI.
- Chặn chủ tiệm mới ở màn hình trắng bắt tải đủ 3 file Excel mới được xem ứng dụng.
- Làm vỡ bất kỳ test nào trong 71 test hiện có của `retailpilot_ai/tests/`.
- Chồng chéo dữ liệu giá vốn giữa các cửa hàng, hoặc cho phép người dùng nhập `base_url` LLM tùy ý gây lỗ hổng SSRF.

---

## 3. Ràng buộc hệ thống & Tài sản sẵn có

- **Môi trường phát triển:** Windows (`LongPathsEnabled = 0`, `MAX_PATH = 260` — dùng `to_long_path()` trong `src/config.py` khi cần); đã có sẵn **Python 3.12** (`pandas`, `numpy`, `scikit-learn`, `ortools`, `openpyxl`, `uvicorn`, `psycopg`) và **Node.js 24 + npm 11**.
- **Không có Git repository trong thư mục hiện tại:** Không ghi đè hoặc xóa nhầm `retailpilot_ai/src/`, `retailpilot_ai/tests/`, `retailpilot_ai/data/`, hay bộ đối chiếu `outputs/retailpilot-kiotviet-demo-chuan/`.
- **Lõi tính toán sẵn có (`retailpilot_ai/src/` — giữ nguyên không sửa phá vỡ):**
  - `cleaner.py`: `ingest_files`, `clean_candidates`, `export_customer_template_bytes`, `export_inventory_template_bytes` (đã tích hợp loại PII theo Luật 91/2025/QH15; chỉ nhận `.xlsx`/`.csv`, từ chối `.xls` nhị phân).
  - `planning_inputs.py`: `read_planning_file`, `reconcile_planning_inputs` (đọc sẵn cột `supplier` vào `matched_terms[sku]["supplier"]`).
  - `analytics.py`: `build_monthly_summary`, `build_sku_summary`, `detect_anomalies`, `build_overview_stats`.
  - `forecasting.py`: `run_forecasting_pipeline`, `get_demand_map` (dự báo ML cho nhóm Tier A `>= 6` tháng đầy đủ; các nhóm khác dùng baseline lịch sử).
  - `optimizer.py`: `solve_ortools_mip`, `evaluate_manual_plan`, `ScenarioParams`, `SkuInputItem`.
  - `simulator.py`: `build_sku_items`, `run_single_scenario`, `compute_approval_stamp`, `export_order_excel_bytes`, `build_audit_payload`.
- **Tương thích ngược tạm thời:** Giữ nguyên `retailpilot_ai/app.py` trong quá trình xây dựng để `tests/test_app_smoke.py` luôn xanh cho tới khi bản mới hoàn thiện và được duyệt thay thế.

---

## 4. Phương án công nghệ đã cân nhắc & Lựa chọn

| Phương án | Mô tả | Đánh đổi | Quyết định |
|---|---|---|---|
| **1. React (Vite + TypeScript + Tailwind + PWA) + FastAPI + PostgreSQL/SQLite** | Frontend SPA + PWA dựng riêng theo Hướng C; 1 backend FastAPI duy nhất bọc `src/`, xử lý auth, lưu trữ cửa hàng, gói cước và xuất Excel/PDF. SQLite khi dev cục bộ, PostgreSQL (vd. Neon) khi phát hành. | Không có SSR cho SEO blog ngay trong app (nếu cần SEO lớn về sau tách trang marketing tĩnh riêng). Đổi lại chỉ vận hành 1 backend duy nhất, phản hồi cực mượt trên 4G cho điện thoại, chi phí server thấp nhất. | **ĐÃ CHỌN** |
| **2. Next.js (App Router + Tailwind) + FastAPI compute service + PostgreSQL** | Next.js lo landing SEO, auth, UI; FastAPI đứng sau chỉ chạy tính toán Python. | Tốt cho SEO tích hợp sẵn, nhưng phải vận hành 2 máy chủ song song (Node + Python), đồng bộ phiên đăng nhập và schema phức tạp, chi phí hạ tầng cao hơn ở v1. | Loại |
| **3. Thuần Python (FastAPI + Jinja2/Tailwind + HTMX/Alpine.js hoặc NiceGUI)** | Không tách frontend JS/TS; server Python render HTML trực tiếp. | Chỉ bảo trì 1 ngôn ngữ, nhưng trải nghiệm di động (chỉnh `−/+` tức thì, chuyển tab mượt, ngăn trượt AI, cài PWA) kém mượt và khó đạt chuẩn thương mại của Hướng C. | Loại |
| **Giữ Streamlit** | Tiếp tục vá CSS trên `app.py`. | Không phù hợp SaaS đa cửa hàng hay UX di động; kẹt ở cảm giác wireframe/công cụ nội bộ. | Loại từ đầu |

---

## 5. Định hướng Thẩm mỹ & Ngôn ngữ Giao diện (Hướng C — Tươi tắn, di động trước)

### 5 dòng định vị thiết kế
- **Sản phẩm:** Trợ lý nhập hàng hằng tuần cho chủ tiệm tạp hóa và cửa hàng bán lẻ nhỏ Việt Nam.
- **Tính cách:** Tươi sáng, thực tế, gọn gàng, nói đúng ngôn ngữ chủ tiệm, tin cậy như ứng dụng ví cửa hàng.
- **Thế giới màu sắc:**
  - Nền trang: `#F3F7F4` (xám lá rất nhạt) và `#FFFFFF` cho thẻ nội dung.
  - Màu chủ đạo & khối tiêu đề: `#0F7B4F` (xanh lá đậm đặc, **không gradient**), hộp lồng bên trong khối tiêu đề dùng `#0B613E`, chữ trắng `#FFFFFF` và chữ phụ `#D5EDE1`.
  - Nhấn nền nhẹ: `#E7F3ED` (nhãn số lượng, tab đang chọn).
  - Chữ chính `#0D1F16`, chữ phụ `#4E6356`, viền thẻ `#DCE6DF`.
  - Trạng thái cảnh báo: Hổ phách `#B45309` (nền `#FFFBF2`, viền `#F1DEC0`) cho *Sắp hết / Đang ôm vốn*; Đỏ dịu `#C0362C` (nền `#FEF2F2`) cho *Hết gấp / Cảnh báo vượt vốn hoặc bán lỗ*.
- **Khoảnh khắc ăn tiền:**
  1. Mở app thấy ngay câu hỏi **"Tuần này nên nhập gì?"** và số tiền cần chi trong khối xanh `#0F7B4F` kèm thanh tiến độ ngân sách.
  2. Chạm 1 trong 3 nút mức vốn (*Tiết kiệm / Vừa đủ / Bán mạnh*) và bấm `− / +` chỉnh số lượng thấy tổng tiền nhảy tức thì.
  3. Sang Bước 2 bấm 1 chạm **"Copy gửi Zalo"** cho từng nhà cung cấp.
- **Dấu ấn nhận diện:** Khối tiêu đề xanh đặc `#0F7B4F` (trên mobile bo tròn đáy `20px`, trên desktop là banner bo `16px`), đi cùng thẻ bo `16px`, chữ số lớn căn thẳng hàng (`font-variant-numeric: tabular-nums`) và nút thao tác cao tối thiểu `44px` dễ bấm một tay.

### Quy tắc trình bày & Chống "AI slop"
- **Font chữ:** `Be Vietnam Pro` (400 / 500 / 600 / 700), dự phòng `system-ui, sans-serif`.
- **Thang khoảng cách:** Bội số của 4px (`4, 8, 12, 16, 24, 32`).
- **Biểu tượng:** Icon nét mảnh `1.5px` (`lucide-react`), tuyệt đối không dùng emoji.
- **Chữ viết:** Viết hoa bình thường theo tiếng Việt tự nhiên; không nhãn viết hoa giãn chữ, không hiệu ứng phát sáng/nhấp nháy, không gradient.
- **Đáp ứng đồng đều Điện thoại & Máy tính:**
  - **Điện thoại (`< 1024px`):** Bố cục 1 cột dạng thẻ, thanh điều hướng cố định dưới đáy gồm 5 tab (*Trang chủ · Nhập hàng · Tồn kho · Dự báo · Tài khoản*), thanh tổng tiền & nút chính ghim ngay trên thanh tab khi đang chọn hàng.
  - **Máy tính (`>= 1024px`):** Thanh điều hướng ngang màu trắng cao `60px` (Logo + 5 mục điều hướng + tên cửa hàng/trạng thái gói), vùng nội dung căn giữa tối đa `1200px`, chia 2 cột hợp lý (~65% / ~35%), Trợ lý AI mở dạng ngăn trượt bên phải (`420px`).

### Bảng chuyển ngữ (Từ thuật ngữ lõi `src/` sang ngôn ngữ chủ tiệm)

| Thuật ngữ trong `src/` | Hiển thị trên giao diện chính |
|---|---|
| `OR-Tools MIP / Safe Greedy` | Đề xuất nhập tối ưu *(ẩn tên thuật toán vào mục "Cách tính")* |
| `Opening stock / Days of cover` | Tồn hiện tại · Còn đủ bán khoảng X ngày |
| `Slow-moving / Excess stock` | Đang ôm vốn, nên bán bớt |
| `Budget constraint / ScenarioParams` | Ngân sách nhập hàng (*Tiết kiệm / Vừa đủ / Bán mạnh*) |
| `Pack size / MOQ` | Quy cách thùng/lốc · Tối thiểu X thùng |
| `Negative margin alert` | Cảnh báo giá nhập cao hơn giá bán |
| `Forecast walk-forward / Tier A-B-C` | Ước lượng sức bán 7 / 14 / 30 ngày tới |
| `InputReconciliation issues` | Các mặt hàng cần kiểm tra thêm trong file |
| `Approval stamp / Audit JSON` | Trạng thái phiếu (*Đã xác nhận*) & Mã lưu vết đơn hàng |

---

## 6. Quy tắc Nghiệp vụ & Khung thời gian tính toán (Đã chốt qua Builder Check)

### 6.1. Nhịp lập kế hoạch đồng bộ 7 / 14 / 30 ngày (Quyết định của chủ dự án)
- **Mặc định toàn hệ thống:** **7 ngày (tuần)**, kèm bộ chọn nhanh **7 ngày · 14 ngày · 30 ngày** đồng bộ trên Tab 1 (Trang chủ), Tab 2 (Đơn nhập), Tab 4 (Dự báo), Trợ lý AI và tiêu đề phiếu xuất (Zalo / Excel / PDF).
- **Quy đổi nhu cầu nhất quán trong `engine_adapter.py`:**
  - Nhu cầu kỳ `horizon_days` được quy đổi tuyến tính từ nhu cầu tháng chuẩn (`scaled_demand = monthly_demand × (horizon_days / 30.0)`), rồi đóng gói thành danh sách `SkuInputItem` đưa thẳng vào `src/optimizer.py` (`solve_ortools_mip` và `evaluate_manual_plan`). Nhờ vậy Trang chủ, Tab 2 và Trợ lý AI luôn khớp nhau 100% từng con số, không lệch hệ số ~4× giữa tuần và tháng.

### 6.2. Công thức 3 mức vốn trên Tab 2 (Quyết định của chủ dự án)
Gọi `recommended_spend` là tổng tiền tối ưu cần chi để phủ 100% nhu cầu thiếu (`unmet_need`) trong khung `horizon_days` đang chọn (nếu cửa hàng đặt sẵn ngân sách tuần mặc định nhỏ hơn, mốc *Vừa đủ* vẫn hiển thị rõ so với ngân sách tiệm):
- **Tiết kiệm:** `budget = 0.70 × recommended_spend`, `demand_delta = 0.0`, `risk_level = "balanced"` → ưu tiên các món sắp hết gấp, lãi tốt trong 70% vốn.
- **Vừa đủ (Mặc định):** `budget = 1.00 × recommended_spend` (hoặc `store.default_budget_vnd` nếu chủ tiệm chọn *"Theo ngân sách tiệm"*), `demand_delta = 0.0`, `risk_level = "balanced"`.
- **Bán mạnh:** `budget = 1.30 × recommended_spend`, **`demand_delta = +0.25`** (tăng nhu cầu dự kiến thêm 25% trước khi đưa vào `solve_ortools_mip`), `risk_level = "balanced"` → đảm bảo trần `unmet_need` trong OR-Tools thực sự mở rộng để mua dư đón cuối tuần/dịp lễ thay vì bị chặn cứng ở mức 100%.
- **Nhập số tiền khác:** Chủ tiệm gõ bất kỳ số tiền nào (`budget_vnd` tùy chọn), kèm tùy chọn nâng cao *"Mức độ dự phòng"* (`conservative` / `balanced` / `optimistic`).

### 6.3. Phạm vi mặt hàng (SKU Cohort) & Cửa hàng ít dữ liệu *(Đề xuất kỹ thuật tự chốt)*
- **Toàn bộ mặt hàng hợp lệ (`ready_skus`):** Không giới hạn chỉ top-8 hay Tier A như bản cũ. Nhóm đủ lịch sử (Tier A) dùng kết quả ML từ `fc.sku_forecasts_df`; nhóm bán ít hơn (Tier B/C) dùng nhu cầu nền an toàn từ `sku_summary` trong `src/analytics.py`, tất cả cùng quy đổi theo `horizon_days`.
- **Cửa hàng mới có dưới 1 tháng hóa đơn đầy đủ:** Vì `src/forecasting.py` trả về bảng dự báo trống khi chưa có ít nhất 1 tháng lịch hoàn chỉnh, `engine_adapter.py` tự động chuyển sang công thức dự phòng theo tốc độ bán trung bình ngày (`qty_sold / active_days × horizon_days`) và hiển thị nhãn nhẹ *"Ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn)"* để chủ tiệm vẫn lên đơn được ngay.
- **Thêm mặt hàng bất kỳ từ Tab 3 (Tồn kho):** Nút **"+ Thêm vào đơn nhập"** luôn cho phép thêm kể cả mặt hàng bán chậm (`demand = 0`) qua `evaluate_manual_plan` (soft override), hiển thị nhắc nhẹ tiếng Việt (*"Món này gần đây ít bán, bạn nhớ kiểm tra lại số lượng"*) mà không chặn Bước 2 xuất/copy đơn.

### 6.4. Quy tắc nạp file linh hoạt 2 file / 3 file & Ánh xạ cột POS *(Quyết định của chủ dự án + đề xuất kỹ thuật)*
- **Chỉ cần 2 file là chạy thật ngay (Hóa đơn bán hàng + Tồn kho):**
  - Khi chủ tiệm tải File 1 (Hóa đơn) + File 2 (Tồn kho) mà **chưa có File 3 (Giá nhập & Nhà cung cấp)**, `engine_adapter.py` tự điền điều kiện nhập mặc định từ lịch sử (`purchase_unit_cost = ref_cost` từ hóa đơn/tồn kho, `pack_size = 1`, `minimum_order_qty = 1`, `supplier = "Nhà cung cấp chung"`), gắn cờ `purchase_terms_confirmed = False` trong metadata lưu vết, và cho phép chủ tiệm sửa nhanh giá nhập hoặc gán tên nhà cung cấp ngay trong app (lưu thành bảng `store_sku_overrides` cho lần sau).
  - **File 3** là tùy chọn khuyến khích để có sẵn quy cách thùng/lốc, số lượng đặt tối thiểu (MOQ), thời gian giao và tên nhà cung cấp tự động.
- **Chấp nhận hợp lệ từng phần & linh hoạt ngày chốt tồn:**
  - Nếu một số dòng bị lệch `ĐVT` hoặc thiếu thông tin (vd. 5/200 mặt hàng), lần nạp vẫn kích hoạt ở trạng thái `ready` cho **195 mặt hàng hợp lệ** và hiển thị thẻ cảnh báo gập gọn *"5 mặt hàng cần kiểm tra trong file"* (tên file, dòng, mã hàng, lý do). Chỉ chuyển sang `needs_fix` khi **0 mặt hàng hợp lệ** hoặc file hỏng không đọc được.
  - Nếu ngày chốt tồn lệch hơn 1 ngày so với ngày hóa đơn cuối, vẫn cho kích hoạt (thay vì xóa trắng tồn kho) kèm thanh cảnh báo *"Ngày chốt tồn lệch X ngày so với ngày bán gần nhất — bạn nhớ kiểm tra lại số tồn thực tế"* và gắn `inventory_confirmed = False` trong audit metadata.
- **Định dạng file & Sapo/iPOS *(Đề xuất kỹ thuật tự chốt)*:**
  - Hỗ trợ **`.xlsx` và `.csv`** (từ chối file `.xls` nhị phân cũ với hướng dẫn 1 dòng *"Mở file bằng Excel → Lưu dưới dạng .xlsx rồi tải lại"*, đồng bộ với `src/cleaner.py`).
  - Lớp `api/services/pos_adapters.py` tự nhận diện các tên cột phổ biến của **KiotViet, Sapo, iPOS**; nếu gặp file lạ không tự khớp đủ cột bắt buộc, giao diện mở ngay **bước ghép cột trực quan** (*"Chọn cột tương ứng với Mã hàng / Tên hàng / Số lượng / Tồn kho"*) và lưu lại cấu hình ghép cột cho cửa hàng đó.

---

## 7. Kiến trúc Thông tin & Chi tiết Màn hình

### 7.1. Khu vực công khai (Chưa đăng nhập)
1. **Trang giới thiệu (`/`)**: Trình bày 3 lợi ích trực diện cho tiệm tạp hóa (Biết nên nhập gì · Tránh đọng vốn · Copy gửi Zalo 1 chạm), hình minh họa giao diện Hướng C, nút **"Dùng thử miễn phí 14 ngày"** và **"Đăng nhập"**.
2. **Bảng giá (`/pricing`)**: Hiển thị gói Dùng thử 14 ngày (0đ), Gói Chủ tiệm theo tháng, và Gói Tiết kiệm theo năm *(mức giá VND và thông tin tài khoản VietQR đọc từ biến môi trường cấu hình để chủ dự án dễ điều chỉnh mà không sửa code)*.
3. **Đăng nhập & Đăng ký (`/login`, `/register`)**: Đăng ký nhanh bằng **Số điện thoại hoặc Email** + mật khẩu + **Tên cửa hàng** (chọn loại hình tiệm). Liên kết *"Quên mật khẩu?"* hiển thị hướng dẫn liên hệ hỗ trợ Zalo/Hotline *(v1 dùng đặt lại thủ công qua API quản trị — xem mục 8.5)*.

### 7.2. Trải nghiệm lần đầu (Đã chốt — Demo-First)
Đăng ký xong vào thẳng **Tab 1 (Trang chủ)** với dữ liệu mẫu **"Tiệm tạp hóa Lan Anh"** (Mì Hảo Hảo, Sữa Vinamilk, Nước mắm Nam Ngư, Dầu ăn Neptune, Coca-Cola, Trứng gà, Bột giặt Omo, Bia Tiger… chạy thật qua lõi `src/`).
- Thanh nhắc màu vàng nhạt ghim trên đầu màn hình khi ở chế độ mẫu: **"Đang xem dữ liệu mẫu để trải nghiệm thử — [Tải file tiệm của bạn]"**.
- Khi chủ tiệm tải thành công bộ file thật, cửa hàng chuyển ngay sang dữ liệu thật; có thể quay lại xem dữ liệu mẫu từ Tab 5 nếu muốn.

### 7.3. Năm màn hình chính sau đăng nhập (khớp 5 tab di động & 5 mục máy tính)

- **Tab 1 — Trang chủ (`/app`):**
  - Khối tiêu đề xanh `#0F7B4F`: Lời chào, ngày hôm nay, bộ chọn nhanh **7 / 14 / 30 ngày**, câu hỏi **"Tuần này nên nhập gì?"** (tự đổi câu chữ theo khung ngày), số **Tiền cần chi** và thanh tiến độ ngân sách.
  - 3 thẻ chỉ số: *Sắp hết hàng*, *Đang ôm vốn*, *Dự kiến bán [7/14/30] ngày tới*.
  - Danh sách ưu tiên *"Đề xuất nhập"* (tích chọn/bỏ chọn nhanh) + khối *"Đang ôm vốn, nên bán bớt"* + nút chính **"Tạo đơn nhập (N mặt hàng)"** nhảy sang Tab 2 giữ nguyên lựa chọn.

- **Tab 2 — Đề xuất & chốt đơn nhập (`/app/orders`) — 2 bước rõ ràng:**
  - **Bước 1 (Chọn mức vốn & rà hàng):** 3 nút mức vốn (*Tiết kiệm / Vừa đủ / Bán mạnh*) + ô nhập số tiền tùy ý + chọn khung ngày 7/14/30 + lọc *Tất cả / Sắp hết gấp / Nhà cung cấp* + thẻ hàng có nút `− / +` chỉnh số lượng theo quy cách + thanh dính dưới đáy với nút **"Xem phiếu theo nhà cung cấp →"**.
  - **Bước 2 (Xem trước & gửi từng nhà cung cấp):** Tự nhóm mặt hàng theo `supplier` (mặt hàng chưa có NCC vào nhóm *"Nhà cung cấp chung"* và cho gán nhanh tên NCC ngay tại chỗ — tự lưu cho lần sau). Mỗi thẻ NCC có nút 1 chạm **"Copy gửi Zalo"** (chép tin nhắn tiếng Việt sạch đẹp gồm tên tiệm, ngày, khung ngày dự kiến, danh sách món + số lượng + tổng tiền). Thanh hành động chung: **"Tải Excel đơn nhập"**, **"In / Tải PDF phiếu nhập"**, và **"Chốt & lưu đơn"** (gắn `approval_stamp` + lưu lịch sử).

- **Tab 3 — Tồn kho (`/app/inventory`):**
  - Lọc 3 trạng thái (*Sắp hết < 5 ngày · Đang ôm vốn > 45 ngày · Ổn định*), tìm kiếm nhanh, hiển thị tồn hiện tại, hàng đang về, số ngày còn đủ bán, vốn đang đọng và nút **"+ Thêm vào đơn nhập"**.

- **Tab 4 — Dự báo bán hàng (`/app/forecast`):**
  - Tóm tắt doanh thu và lượng bán dự kiến theo khung **7 / 14 / 30 ngày**, 1 biểu đồ gọn sạch (Recharts màu `#0F7B4F` và xám trung tính), danh sách hàng dự kiến bán chạy / chững lại, và mục gập gọn tùy chọn *"Xem chi tiết độ tin cậy dữ liệu"*.

- **Tab 5 — Tài khoản, Dữ liệu & Gói cước (`/app/account`):**
  - **Nạp dữ liệu cửa hàng:** Chọn nguồn (*KiotViet · Sapo · iPOS · Excel mẫu*), hướng dẫn xuất file 3 bước, nút tải file mẫu, tải 2 file bắt buộc (Hóa đơn + Tồn kho) & 1 file tùy chọn (Giá nhập & NCC), bước ghép cột nếu file khác mẫu, báo cáo mặt hàng hợp lệ/cần sửa và lịch sử các lần nạp.
  - **Lịch sử đơn nhập đã chốt:** Xem lại đơn cũ, Copy lại tin Zalo, tải lại Excel/PDF.
  - **Thông tin tiệm & Gói dịch vụ:** Đổi tên tiệm, ngân sách mặc định, khung ngày mặc định, xem trạng thái gói (*Dùng thử còn X ngày / Đang hoạt động / Đã hết hạn*) và màn hình nâng cấp VietQR.
  - **Cài đặt Trợ lý AI:** Công tắc bật/tắt hỗ trợ diễn giải AI nâng cao trên đám mây (mặc định tắt, chạy cục bộ) và công tắc che giá vốn (mặc định bật).

- **Thành phần toàn cục — Nút nổi "Hỏi trợ lý AI":**
  - Mở ngăn trượt phải (`420px` desktop) hoặc bottom sheet (`75vh` mobile), không che nút CTA chính.
  - 3–4 câu hỏi gợi ý bấm chạy ngay: *"Nếu tuần này chỉ có 4 triệu thì nhập gì?"*, *"Món nào đang ôm vốn nhiều nhất?"*, *"Vì sao khuyên nhập nhiều mặt hàng đứng đầu?"*.
  - Trả lời hoàn toàn bằng ngôn ngữ chủ tiệm (không lọt thuật ngữ kỹ thuật), có nút hành động trực tiếp (vd. **"Áp dụng mức vốn 4 triệu vào đơn nhập"**).

---

## 8. Kiến trúc Kỹ thuật, Cơ sở dữ liệu & Hợp đồng API

### 8.1. Cấu trúc mã nguồn trong `retailpilot_ai/`
```text
retailpilot_ai/
├── src/                  # GIỮ NGUYÊN 100% lõi thuần Python (71 tests xanh)
├── tests/                # GIỮ NGUYÊN 71 tests lõi
├── tests_api/            # Bộ test tích hợp FastAPI mới
├── api/                  # Backend FastAPI mới
│   ├── main.py           # Khởi tạo app, CORS, exception handlers, static PWA build
│   ├── config.py         # Biến môi trường (DATABASE_URL, JWT_SECRET, ADMIN_API_KEY, VIETQR_*, LLM_*)
│   ├── db.py             # SQLAlchemy engine & session (SQLite dev / PostgreSQL prod)
│   ├── models.py         # User, Store, StoreSkuOverride, Subscription, DatasetUpload, AnalysisSnapshot, PurchaseOrder
│   ├── auth.py           # Hash mật khẩu (Argon2/bcrypt), JWT/HttpOnly cookie, tenant guard, paywall guard, admin guard
│   ├── routers/          # auth, store, subscription, datasets, dashboard, orders, copilot, admin
│   └── services/
│       ├── engine_adapter.py   # Gọi src/*, quy đổi 7/14/30 ngày, fallback 2 file & ngắn ngày
│       ├── pos_adapters.py     # Chuẩn hóa header KiotViet/Sapo/iPOS + áp dụng column mapping
│       ├── copilot_service.py  # Bộ phân loại câu hỏi chủ tiệm + diễn giải sạch thuật ngữ (gọi số liệu từ src)
│       ├── demo_seed.py        # Tạo dữ liệu mẫu "Tiệm tạp hóa Lan Anh" chạy qua đúng lõi src/
│       └── pdf_export.py       # Xuất phiếu nhập hàng PDF hỗ trợ Unicode tiếng Việt
└── web/                  # Frontend React 19 + Vite + TypeScript + Tailwind CSS + PWA
```

### 8.2. Cơ sở dữ liệu (SQLAlchemy — SQLite cục bộ / PostgreSQL triển khai thật)
Mọi bảng nghiệp vụ đều gắn `store_id` và truy vấn bắt buộc lọc theo `store_id` của người dùng đã xác thực:

- **`users`**: `id`, `identifier` (email hoặc SĐT, unique), `password_hash`, `full_name`, `created_at`.
- **`stores`**: `id`, `owner_id`, `name`, `business_type`, `pos_source`, `default_budget_vnd`, `default_horizon_days` (mặc định `7`), `column_mappings_json`, `ai_cloud_enabled` (mặc định `False`), `ai_mask_cost` (mặc định `True`), `active_upload_id`, `is_demo_mode`, `created_at`.
- **`store_sku_overrides`**: `id`, `store_id`, `sku`, `supplier_name`, `purchase_unit_cost`, `pack_size`, `minimum_order_qty`, `updated_at` *(lưu nhà cung cấp/giá nhập chủ tiệm tự gán khi chưa có File 3 để tái sử dụng cho các tuần sau)*.
- **`subscriptions`**: `id`, `store_id`, `plan_code` (`trial`, `starter_monthly`, `starter_yearly`), `status` (`trialing`, `active`, `past_due`, `expired`), `trial_ends_at`, `current_period_end`, `upgrade_request_note`, `upgrade_requested_at`, `updated_at`.
- **`dataset_uploads`**: `id`, `store_id`, `pos_source`, `is_demo`, `status` (`ready`, `needs_fix`, `failed`), `data_sha256`, `filenames_json`, `storage_dir`, `has_terms_file`, `inventory_confirmed`, `purchase_terms_confirmed`, `reconciliation_issues_json`, `warnings_json`, `branch`, `stock_date`, `created_at`.
- **`analysis_snapshots`**: `id`, `store_id`, `upload_id`, `overview_json`, `sku_summary_json`, `forecast_json`, `stock_and_terms_json`, `short_history_fallback`, `created_at` *(cache kết quả chạy `cleaner` + `analytics` + `forecasting` sau mỗi lần nạp file để tối ưu ngân sách phản hồi dưới 1–2 giây)*.
- **`purchase_orders`**: `id`, `store_id`, `upload_id`, `status` (`confirmed`), `horizon_days`, `budget_vnd`, `total_cost_vnd`, `item_count`, `approval_stamp`, `supplier_groups_json`, `items_json`, `audit_payload_json`, `created_at`.

### 8.3. Hợp đồng REST API (`/api/v1`)
- **Xác thực:** `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`.
- **Cửa hàng & Gói cước:** `GET /store`, `PATCH /store` (gồm tên tiệm, ngân sách, khung ngày mặc định, `ai_cloud_enabled`, `ai_mask_cost`), `GET /subscription`, `POST /subscription/upgrade-request`, `GET /pricing` (công khai — trả giá gói & thông tin VietQR cấu hình từ env).
- **Dữ liệu đầu vào:** `POST /datasets/activate-demo`, `POST /datasets/inspect-headers` (kiểm tra cột trước khi tải để bật bước ghép cột nếu cần), `POST /datasets/upload` *(khóa khi hết hạn)*, `GET /datasets`, `GET /datasets/templates/{kind}` (`sales` | `stock` | `terms`).
- **Màn hình phân tích:** `GET /dashboard/summary?horizon_days=7`, `GET /inventory?horizon_days=7`, `GET /forecast?horizon_days=7`.
- **Lập & chốt đơn (2 bước):**
  - `POST /orders/optimize` *(khóa khi hết hạn)* — nhận `{ horizon_days, preset_mode, budget_vnd, risk_level, manual_overrides, supplier_overrides }`, trả về 3 mốc vốn, danh sách mặt hàng tối ưu, nhóm theo `supplier`, cảnh báo tiếng Việt dễ hiểu và KPI.
  - `PATCH /store/sku-overrides` *(khóa khi hết hạn)* — lưu nhanh tên nhà cung cấp / giá nhập chủ tiệm sửa ở Bước 2.
  - `POST /orders` *(khóa khi hết hạn)* — chốt & lưu đơn kèm `approval_stamp` và `audit_payload`.
  - `GET /orders`, `GET /orders/{order_id}`, `GET /orders/{order_id}/export/excel`, `GET /orders/{order_id}/export/pdf`, `GET /orders/{order_id}/zalo-text` *(xem & xuất lại đơn ĐÃ CHỐT luôn được phép kể cả khi hết hạn)*.
- **Trợ lý AI:** `POST /copilot/ask` *(khóa khi hết hạn)* — nhận `{ question, horizon_days, current_budget_vnd }`, chạy qua `api/services/copilot_service.py` (dùng số liệu thật từ lõi `src/`, diễn giải hoàn toàn bằng ngôn ngữ chủ tiệm).
- **Quản trị nội bộ (Headless, bảo vệ bằng `X-Admin-Key`):**
  - `POST /admin/subscriptions/{store_id}/activate` — kích hoạt gói trả phí sau khi xác nhận chuyển khoản VietQR.
  - `POST /admin/users/{user_id}/reset-password` — hỗ trợ đặt lại mật khẩu tạm cho khách quên mật khẩu.

### 8.4. Chính sách Trợ lý AI & LLM đám mây *(Đề xuất kỹ thuật tự chốt)*
- **Không render thô markdown của `src/copilot.py`:** `api/services/copilot_service.py` xử lý trực tiếp các ý định câu hỏi đời thường (mô phỏng ngân sách linh hoạt không cần từ khóa cứng, hỏi hàng ôm vốn nhiều nhất, hỏi lý do nhập món đứng đầu, hỏi tổng quan bán chạy), gọi thẳng `src/optimizer.py` / `src/analytics.py` lấy số chính xác và diễn đạt bằng tiếng Việt đời thường, sạch 100% thuật ngữ kỹ thuật.
- **LLM đám mây do nền tảng quản lý (Platform-managed):** Chỉ quản trị hệ thống mới cấu hình `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` trong biến môi trường server; cửa hàng không tự nhập URL API (loại bỏ hoàn toàn lỗ hổng SSRF và gánh nặng lưu API key của từng khách). Cửa hàng chỉ chọn bật/tắt `ai_cloud_enabled` và `ai_mask_cost` (mặc định che giá vốn trước khi gửi).

### 8.5. Ranh giới Khóa khi hết hạn dùng thử (Quyết định của chủ dự án)
Khi `subscription.status == "expired"` (hết 14 ngày dùng thử chưa kích hoạt gói):
- **Vẫn được phép (chỉ đọc dữ liệu & lịch sử của chính mình):** Xem lại Dashboard, Tồn kho, Dự báo trên bộ dữ liệu cũ; xem lại, tải lại Excel/PDF và Copy lại tin Zalo của các **đơn đã chốt trước đây**; gửi yêu cầu nâng cấp gói.
- **Bị khóa (backend trả `402 Payment Required`, frontend hiện hộp thoại nâng cấp VietQR):** Tải file dữ liệu mới (`POST /datasets/upload`), tính/tối ưu đơn nhập mới (`POST /orders/optimize`), Copy gửi Zalo cho đơn mới chưa chốt, lưu đơn mới (`POST /orders`), sửa override hàng hóa và hỏi Trợ lý AI (`POST /copilot/ask`).

### 8.6. Bảo mật, Riêng tư & Hiệu năng
- Hash mật khẩu bằng Argon2/bcrypt, phiên đăng nhập bằng HttpOnly cookie hoặc JWT ngắn hạn; kiểm tra `store_id` ở mọi truy vấn; kiểm tra kích thước (`<= 20MB/file`) và phần mở rộng (`.xlsx`/`.csv`).
- PII khách mua lẻ được gỡ bỏ tự động qua `src/cleaner.py` (Luật 91/2025/QH15).
- PWA chỉ cache app shell tĩnh (HTML/CSS/JS/font) để cài icon lên màn hình chính; không lưu dữ liệu giá vốn cửa hàng vào bộ nhớ offline trình duyệt, và xóa sạch bộ nhớ tạm trạng thái (TanStack Query cache) ngay khi đăng xuất.
- `run_forecasting_pipeline` chạy 1 lần lúc nạp file và lưu kết quả vào `analysis_snapshots`; khi đổi mức vốn ở Tab 2 chỉ gọi `solve_ortools_mip(..., time_limit_ms=1500)` để đảm bảo tốc độ phản hồi mượt.

---

## 9. Những phần giao cho kỹ sư triển khai tự quyết (Left to the Builder)

- Cấu trúc thư mục chi tiết bên trong `retailpilot_ai/web/src/`, lựa chọn state/fetching (gợi ý: TanStack Query + Context/Zustand nhẹ) và thư viện biểu đồ nhẹ (gợi ý: Recharts).
- Lựa chọn thư viện xuất PDF hỗ trợ Unicode tiếng Việt (`Be Vietnam Pro` / `DejaVu Sans`) chạy ổn định trên cả Windows lẫn Linux mà không đòi hỏi thư viện hệ thống nặng (ví dụ `reportlab` nhúng font `.ttf`).
- Thiết lập tạo/cập nhật bảng DB (SQLAlchemy + Alembic hoặc init script), sinh bộ icon PWA tối giản theo màu `#0F7B4F`, và chi tiết animation chuyển cảnh mượt.
- Tổ chức test trong `tests_api/` (FastAPI `TestClient`) và test frontend (Vitest + Playwright).

---

## 10. Tiêu chí nghiệm thu (Verification & Acceptance)

- Toàn bộ **71 test** hiện hữu trong `retailpilot_ai/tests/` giữ nguyên trạng thái đạt 100%.
- Bộ test API mới (`tests_api/`) kiểm chứng đầy đủ: đăng ký/đăng nhập, cô lập 2 cửa hàng độc lập, kích hoạt dữ liệu mẫu tạp hóa, nạp 2 file (Hóa đơn + Tồn kho) và nạp đủ 3 file từ `outputs/retailpilot-kiotviet-demo-chuan/`, dữ liệu ngắn ngày `< 1` tháng, tối ưu đồng bộ 7/14/30 ngày với 3 mức vốn (xác nhận *Bán mạnh* thực sự tăng số lượng nhập), chỉnh tay số lượng, nhóm đơn theo nhà cung cấp, xuất Excel/PDF/Zalo, lưu lịch sử đơn, khóa đúng ranh giới hết hạn `402`, kích hoạt gói bằng `X-Admin-Key`, và Trợ lý AI xử lý đúng 3 câu hỏi gợi ý không lọt thuật ngữ cấm.
- Frontend `web/` build sạch không lỗi TypeScript, kiểm tra trực quan bằng Playwright trên **cả máy tính (`1440×900`) và điện thoại (`390×844`)** cho toàn bộ trang công khai, 5 tab chính, quy trình 2 bước chốt đơn, bước ghép cột upload và ngăn trượt Trợ lý AI — đảm bảo hiển thị chuẩn dấu tiếng Việt, không vỡ khung, không tràn chữ và sạch 100% dấu vết "AI slop".
