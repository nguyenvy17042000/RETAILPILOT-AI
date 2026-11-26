# Kế hoạch Triển khai RETAILPILOT AI (Vòng 2 MVP)

Căn cứ trên tài liệu thiết kế đã duyệt tại `docs/specs/2026-11-21-retailpilot-ai-design.md`.

## Giai đoạn 1 — Hạ tầng dự án & Pipeline làm sạch dữ liệu (`cleaner.py`)
1. Khởi tạo `requirements.txt` và cài đặt `streamlit`, `plotly`, `pytest` (cùng `pandas`, `numpy`, `scikit-learn`, `ortools`, `openpyxl` đã sẵn có).
2. Xây dựng `src/config.py`: hằng số nghiệp vụ, ngưỡng cảnh báo (`BIEN_LAI_BAT_THUONG > 0.75`), ngưỡng phân hạng SKU (`A >= 6T`, `B: 2-5T`, `C: 1T`), 3 kịch bản mẫu demo Tab 4, helper xử lý đường dẫn dài Windows (`\\?\`), danh sách cột whitelist loại bỏ PII.
3. Xây dựng `src/cleaner.py`:
   - Hỗ trợ đọc **4 nguồn đầu vào** về cùng 1 hợp đồng dữ liệu chuẩn (`transactions_clean`, `transactions_exceptions`, `reconciliation_stats`):
     1. 1 file khách hàng chuẩn (`customer_sales_input_demo.xlsx` / CSV chuẩn 9 cột).
     2. Nhiều file hóa đơn thô `.xlsx` hoặc file `.zip` (`DỮ LIỆU CHƯA LÀM SẠCH.zip`).
     3. Workbook đã làm sạch (`retailpilot_clean.xlsx` hoặc file Vòng 1 `01_GIAO_DICH_HOP_LE`).
   - Thực thi làm sạch 3 tầng (`revenue` / `sku` / `profit`), tách trùng chính xác (giữ nguyên 2 dòng khác tên ở File 10, tách đúng dòng 148 File 1 / dòng 146 file gộp), gắn cờ `is_complete_period` cho tháng cuối chưa đủ ngày (`< 25`), gắn `warning_flags` và loại mọi cột PII ngoài whitelist.
   - Cung cấp hàm xuất file mẫu khách hàng (`.xlsx`/`.csv`) và file mẫu tồn kho (`.xlsx`).
4. Xây dựng `scripts/build_clean_dataset.py` tạo chính thức:
   - `data/customer_sales_input_demo.xlsx` (1 file kiểu khách hàng thật nộp vào)
   - `data/customer_inventory_sample.xlsx` (file mẫu tồn kho 31 mã Nhóm A)
   - `data/processed/retailpilot_clean.xlsx` (file đã làm sạch & tổng hợp đối chiếu 100% Vòng 1)
5. Viết & chạy `tests/test_cleaner.py`: đối chiếu khớp 100% (`2.411` dòng, `8.715.979.882,31 VND`, `2.350` dòng lãi `906.865.241,99 VND`, `122` ngoại lệ, loại bỏ PII, test cả đọc từ ZIP lẫn từ 1 file khách hàng).

## Giai đoạn 2 — Phân tích Kinh doanh & Dự báo AI Hướng 3 (`analytics.py`, `forecasting.py`)
1. Xây dựng `src/analytics.py`: tổng hợp theo tháng, tổng hợp theo SKU (trung vị giá bán/giá vốn gồm cả T11 để khớp Sheet 04/06), phân hạng sẵn sàng (`Nhóm A / B / C / Mới T11`), xác định động `Top 8 mã tiêu biểu`, phát hiện 4 cặp SKU lệch hoa/thường và các cảnh báo bất thường.
2. Xây dựng `src/forecasting.py`:
   - Tạo đặc trưng hoàn toàn nhân quả (`strictly < t`) kèm cấu trúc hóa đơn (`n_tx`, `tx_ma3`, `lumpiness_3`, `avg_order_size_3`, `active_rate`, `price_log`, `spike_ratio`).
   - Backtest Expanding Window (`T7–T10`, cố định `random_state = 42`, chọn Global Panel `>= 3T` strictly trên `< t` ở từng fold) cho 5 mô hình thuần ngoài mẫu: `RF-Residual` (log-ratio quanh MA-3), `RF-log1p`, `GBDT-L1`, `MA-3 (V1)`, `Exp-Mean`.
   - Auto-Fallback theo từng SKU Nhóm A: chọn AI nếu WAPE kiểm thử `<` cơ sở tốt nhất và tổng thực tế > 0; ngược lại tự chuyển về cơ sở tốt nhất kèm nhãn cảnh báo.
   - Dự báo trọn tháng kỳ tới (`2026-11`) với **3 mức rủi ro đơn điệu** (`Thận trọng <= Kỳ vọng <= Lạc quan`) kèm cột tham chiếu thực tế `10 ngày đầu T11`, dự báo cơ sở cho 270 mã Nhóm B (tra cứu phụ) và hàm sinh giải thích tiếng Việt cục bộ.
   - Hạ cấp an toàn nếu dữ liệu tải lên có `< 6` tháng đủ.
3. Viết & chạy `tests/test_forecasting.py`: kiểm tra không rò rỉ dữ liệu, tính tái lập (`seed=42`), tính đơn điệu 3 mức rủi ro, phân hạng tổng khớp `963 SKU`, cơ chế fallback hoạt động đúng, và hạ cấp an toàn khi lịch sử ngắn.

## Giai đoạn 3 — Tối ưu Google OR-Tools MIP & Mô phỏng What-if (`optimizer.py`, `simulator.py`)
1. Xây dựng `src/optimizer.py`:
   - Kiểm tra biên đầu vào chuẩn Sheet 06 Row 9 (trả trạng thái `KIỂM TRA LẠI` kèm danh sách lỗi cụ thể).
   - Làm tròn nhu cầu 2 bước (`ceil(D_base * (1 + demand_delta))`) và công thức KPI chuẩn khi có tồn đầu kỳ `s_i >= 0`.
   - Bộ giải `solve_greedy_v1` (khớp 100% Sheet 06, sắp xếp tất định) và `solve_ortools_mip` (`SCIP`/`CBC`, `relative_mip_gap = 0.0`, 2 giai đoạn tuần tự tối đa hóa lãi gộp rồi số lượng, hậu kiểm `spent <= budget`, tự chặn `x_i = 0` và cảnh báo `BIEN_LAI_AM` khi `p_adj <= c_adj`).
   - Hàm đánh giá Soft Override (`evaluate_manual_plan`) tính KPI trung thực và trả cờ cảnh báo (`Vượt ngân sách`, `Nhập mã lỗ`, `Vượt nhu cầu`).
2. Xây dựng `src/simulator.py`: chạy song song Kịch bản A vs B (hỗ trợ cả OR-Tools MIP và Greedy V1), tính bảng chênh lệch KPI, nạp 3 kịch bản mẫu demo, xuất file đơn nhập hàng (`.xlsx`/`.csv`) và lưu/đọc bản chụp kiểm toán `audit_logs/<timestamp>_<slug>.json`.
3. Viết & chạy `tests/test_optimizer.py` & `tests/test_simulator.py`: khớp 100% Sheet 06 (90M & 45M), MIP >= Greedy trên mọi mức ngân sách (chứng minh +129.521 VND ở 75M và cứu lỗ +1.021.422 VND ở 90M sốc giá), 100% tuân thủ ngân sách, các ca biên (vốn = 0, vốn < min_cost, tồn lẻ, giảm cầu > 100%), Soft Override, và round-trip Audit JSON.

## Giai đoạn 4 — Giao diện Web Streamlit (`app.py`), Tài liệu & Kiểm chứng cuối
1. Xây dựng `app.py` với giao diện sáng, gọn, tiếng Việt kinh doanh rõ ràng, điều hướng 4 màn hình độc lập + `@st.fragment` + `@st.cache_data` theo SHA-256:
   - Màn hình 1: Dữ liệu & Tổng quan Kinh doanh (upload 1 file khách hàng / ZIP / file chuẩn, KPI, biểu đồ tháng, cảnh báo & bảng 122 ngoại lệ).
   - Màn hình 2: Dự báo Nhu cầu AI (phân hạng A/B/C+T11, bảng thi đấu MAE/WAPE ngoài mẫu, bảng dự báo 3 mức + cột T11 10 ngày, biểu đồ chi tiết + giải thích tiếng Việt, mục thu gọn tra cứu Nhóm B & C).
   - Màn hình 3: Kế hoạch Nhập hàng Tối ưu (chọn ngân sách, nguồn nhu cầu, phong cách An toàn/Cân bằng/Tăng trưởng, nhập/upload tồn kho đầu kỳ, banner so sánh OR-Tools vs Greedy, bảng duyệt & sửa tay mềm `Chốt nhập`, xuất đơn Excel/CSV & lưu kiểm toán JSON).
   - Màn hình 4: Mô phỏng Kịch bản & Giá/Khuyến mãi (3 nút mẫu demo 1 chạm, đối chiếu A vs B thời gian thực, biểu đồ so sánh, cảnh báo mã lỗ, lưu kiểm toán JSON).
2. Viết `README.md` hướng dẫn cài đặt, chạy `pytest` và chạy `streamlit run app.py`.
3. Kiểm chứng toàn diện: chạy toàn bộ `pytest -v`, kiểm tra chạy thực tế ứng dụng Streamlit trên localhost và rà soát độ ổn định/tốc độ phản hồi.
