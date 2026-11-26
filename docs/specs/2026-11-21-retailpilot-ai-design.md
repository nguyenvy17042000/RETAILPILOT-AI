# RETAILPILOT AI — Tài liệu Thiết kế Sản phẩm (Vòng 2 MVP)

- **Ngày lập:** 2026-11-21 *(ĐÃ DUYỆT — bổ sung chuẩn 1 file đầu vào khách hàng `customer_sales_input_demo.xlsx`)*
- **Dự án:** RETAILPILOT AI — Nền tảng hỗ trợ ra quyết định kinh doanh ứng dụng trí tuệ nhân tạo (Cuộc thi *AI IN ECONOMICS 2026* – HCMUTE)
- **Phạm vi:** Nguyên mẫu sản phẩm khả dụng tối thiểu (MVP Vòng 2) chạy cục bộ trên máy tính
- **Chuẩn file khách hàng tải lên:** 1 sheet (`Lich_su_ban_hang`) gồm 9 cột (`Ngày giao dịch`, `Số hóa đơn`, `Mã sản phẩm (SKU)`, `Tên sản phẩm`, `ĐVT`, `Số lượng`, `Đơn giá bán (VND)`, `Thành tiền (VND)`, `Giá vốn (VND)`), không chứa cột tính toán sẵn của hệ thống và không chứa PII; kèm file mẫu tồn kho tùy chọn (`Ton_kho_dau_ky`). App hỗ trợ nạp cả 1 file chuẩn kiểu khách hàng này, file `.zip`/nhiều file hóa đơn thô, hoặc file đã làm sạch.

---

## 1. Bối cảnh, Ý định & Lý do xây dựng (Intent & Why)

Các chủ cửa hàng bán lẻ và nhân sự phụ trách mua hàng (cụ thể trên dữ liệu thực tế ngành **thiết bị vệ sinh & vật tư hoàn thiện**) đối mặt với bài toán hằng tháng: **với một mức ngân sách cố định, nên nhập những mã hàng (SKU) nào và số lượng bao nhiêu?** Nhập dư gây chôn vốn tồn kho; nhập thiếu làm mất khách và doanh thu.

**Vì sao không dừng ở Excel hay đẩy thẳng file vào ChatGPT/Gemini?**
1. **Bảo mật bí mật kinh doanh:** File hóa đơn chứa giá vốn, biên lợi nhuận và doanh thu thực — không thể gửi lên dịch vụ AI đám mây bên ngoài (đồng thời tuân thủ Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15). RetailPilot AI chạy **100% cục bộ**.
2. **Độ chính xác lặp lại & Kiểm chứng được từng đồng:** ChatGPT/Gemini là mô hình ngôn ngữ nên dễ sai số trên bảng hàng nghìn dòng và không đảm bảo nghiệm tối ưu ngân sách. RetailPilot AI tách rõ **AI dự báo có tự kiểm chứng sai số** với **Toán tối ưu nguyên (Google OR-Tools)** đảm bảo tuân thủ 100% ngân sách và tự chặn mã bị lỗ.
3. **Trải nghiệm "Bàn thí nghiệm ra quyết định" tương tác trực tiếp:** Chủ cửa hàng chỉ cần kéo ngân sách, sốc giá nhập/giá bán hoặc đổi phong cách rủi ro (*An toàn – Cân bằng – Tăng trưởng*) để thấy ngay 2 phương án nhảy số so sánh cạnh nhau trong chưa đầy 0,1 giây.

**Định vị sản phẩm:** Trung thực, không thổi phồng năng lực AI, không over-engineering — nhưng **nổi bật và đẳng cấp ở tư duy quản trị rủi ro kinh tế** nhờ kết nối trực tiếp độ bất định của dự báo AI vào bài toán phân bổ vốn thực tế. **Người quản lý luôn là người kiểm tra và phê duyệt cuối cùng.**

---

## 2. Mục tiêu, Phạm vi loại trừ & Phản mục tiêu (Goals, Non-Goals, Anti-Goals)

### 2.1. Mục tiêu (Goals)
1. **Pipeline làm sạch tự động & Chốt 1 bộ dữ liệu thử nghiệm chuẩn:**
   - Đọc trực tiếp 10 file hóa đơn thô (`XUAT HOA DON (1)..(10).xlsx` trong `DỮ LIỆU CHƯA LÀM SẠCH.zip`), thực thi đúng quy tắc làm sạch Vòng 1 và xuất ra **1 bộ dữ liệu chuẩn cố định** đối chiếu khớp 100% số liệu đã nộp Vòng 1: `2.411` dòng hợp lệ, giá trị bán `8.715.979.882,31 VND`, `2.352` dòng đủ mã hàng, `2.350` dòng tính lãi gộp `906.865.241,99 VND`, và `122` dòng ngoại lệ truy vết đầy đủ (`file nguồn + dòng nguồn + lý do`).
   - Ứng dụng hỗ trợ đồng thời: dùng bộ dữ liệu chuẩn chốt sẵn, hoặc tải lên mới (nhiều file hóa đơn thô `.xlsx`, file `.zip` chứa các file thô, workbook Vòng 1, hoặc file chuẩn hóa `.csv`/`.xlsx` theo mẫu tải về sẵn trên giao diện).
2. **Bước 1 — Phân tích Kinh doanh & Minh bạch Ngoại lệ:**
   - Hiển thị tổng quan doanh thu, sản lượng, lãi gộp, biên lãi theo tháng; tự gắn cờ kỳ chưa đủ tháng (`2026-11` chốt `10/11/2026`).
   - Hiển thị rõ bảng ngoại lệ (122 dòng) và các cảnh báo chất lượng dữ liệu (`18` giao dịch bán dưới giá vốn, `1` giao dịch biên lãi bất thường 92,1% `DXI60`, `4` cặp SKU lệch chữ hoa/thường).
3. **Bước 2 — Dự báo Nhu cầu AI "Biết lượng sức mình" & Khoảng rủi ro (Hướng 3):**
   - **Tự phân hạng độ sẵn sàng SKU** trên 10 tháng đủ (`2026-01`..`2026-10`):
     - *Nhóm A — Bán đều (≥ 6 tháng có đơn, 31 SKU):* Đủ lịch sử cho AI học, thi đấu và lập kế hoạch nhập hàng ở Tab 3–4.
     - *Nhóm B — Bán thưa (2–5 tháng có đơn, 270 SKU):* Dùng công thức cơ sở + cảnh báo dữ liệu thưa; hiển thị ở **một mục tra cứu phụ trong Tab 2** *(quyết định đã chốt: không đưa vào Tab 3–4 để giữ giao diện sạch và tối ưu sắc nét)*.
     - *Nhóm C — Siêu thưa (chỉ 1 tháng có đơn, 653 SKU) & nhóm phát sinh mới ở kỳ chưa đủ T11 (9 SKU):* Tách rõ số lượng (`31 + 270 + 653 + 9 = 963 SKU`) sang mục quan sát riêng, **không ép AI đoán bừa**.
   - **Kỳ mục tiêu dự báo:** Dự báo **trọn tháng tiếp theo (`2026-11` đủ tháng)** chỉ từ các tháng đủ (`T1..T10`), đồng thời hiển thị cột `Thực tế 10 ngày đầu T11` hoàn toàn mang tính tham chiếu quan sát (không đưa vào huấn luyện hay kiểm thử).
   - **Thi đấu công khai không rò rỉ dữ liệu:** Chia tập kiểm thử theo thời gian (Expanding Window / `TimeSeriesSplit`, đánh giá trên `T7–T10`), chấm **MAE** và **WAPE** cho 5 mô hình thuần túy ngoài mẫu (`RF-Residual`, `RF-log1p`, `GBDT-L1`, `MA-3`, `Exp-Mean`). Mọi bước chọn tập huấn luyện Global Panel và tính đặc trưng đều chỉ dùng dữ liệu strictly `< t`.
   - **Tự động chuyển dự phòng (Auto-Fallback) theo từng SKU:** So sánh mô hình ML tốt nhất với phương pháp cơ sở tốt nhất (`MA-3`, `Exp-Mean`); chỉ dùng dự báo ML khi SKU thuộc Nhóm A và WAPE kiểm thử quá khứ của ML thấp hơn cơ sở, ngược lại tự động dùng phương pháp cơ sở và gắn nhãn cảnh báo minh bạch.
   - **Đầu ra 3 mức dự báo rủi ro:** `Thận trọng (An toàn)` ≤ `Kỳ vọng (Cân bằng)` ≤ `Lạc quan (Tăng trưởng)` — luôn không âm, đơn điệu, gắn với sai số kiểm thử thực tế của từng mã.
   - **Giải thích bằng tiếng Việt đời thường (100% cục bộ):** Tự sinh giải thích ngắn gọn, rõ ràng cho từng mã hàng (vì sao chọn AI hay cơ sở, yếu tố kéo tăng/giảm như đơn công trình đột biến, mức sai số lịch sử).
4. **Bước 3 — Tối ưu Nhập hàng (Google OR-Tools) & Bàn thí nghiệm Kịch bản (What-if):**
   - Giải bài toán quy hoạch nguyên hỗn hợp (MIP) bằng **Google OR-Tools**: tối đa hóa tổng lãi gộp dự kiến dưới ràng buộc **100% không vượt ngân sách**, số lượng nhập nguyên không âm, không vượt nhu cầu chưa đáp ứng, và **tự động chặn mã hàng có biên lãi ≤ 0** (kèm cảnh báo đỏ).
   - **Nối trực tiếp 3 mức dự báo rủi ro vào nút chọn phong cách nhập hàng:** `An toàn` ↔ `Cân bằng` ↔ `Tăng trưởng` (khi dùng `Nguồn nhu cầu = Dự báo AI`).
   - **So sánh trực diện OR-Tools MIP vs Quy tắc tham lam Greedy (Vòng 1):** Giữ nguyên hành vi Greedy Vòng 1 (khớp Sheet 06) làm mốc đối chiếu để chứng minh trực quan lợi ích của OR-Tools MIP (tăng lãi gộp, tận dụng tiền lẻ, và tự chặn mã biên lãi âm khi sốc giá).
   - **Phân tích Giá/Khuyến mãi & So sánh 2 Kịch bản song song (A vs B):** Thay đổi đồng thời ≥ 2 tham số *(Ngân sách, % Giá vốn, % Giá bán/Khuyến mãi, % Nhu cầu, Phong cách rủi ro, Tồn đầu kỳ từng SKU)* trên cùng bộ KPI.
   - **Quyền duyệt của con người & Sửa tay mềm (Soft Override — đã chốt):** Cho phép chủ tiệm chỉnh tồn kho đầu kỳ và sửa tay cột `Chốt nhập`. Nếu chỉnh tay làm vượt ngân sách, nhập mã đang lỗ, hoặc vượt nhu cầu: **vẫn cho phép lưu/xuất đơn**, nhưng tính KPI trung thực (`SL bán = min(Nhu cầu, Tồn + Chốt nhập)`), bật cảnh báo đỏ nổi bật (`Vượt ngân sách +X VND`, `Nhập mã biên lãi âm`, `Vượt nhu cầu`), và đóng dấu `manual_override: true`, `budget_compliant: false` trong bản chụp kiểm toán `JSON`.
5. **Bộ kiểm thử tự động (`pytest`):** Bao phủ đầy đủ 4 tiêu chí Bảng 1 và các ca biên Mục 4.4 (đối chiếu 100% số Vòng 1, vốn = 0, vốn nhỏ hơn giá 1 sản phẩm, tồn kho lẻ/âm, giảm cầu > 100%, 100% ca hợp lệ tuân thủ ngân sách, không rò rỉ dữ liệu, đơn điệu 3 mức rủi ro, chặn mã lỗ).

### 2.2. Ngoài phạm vi Vòng 2 (Non-Goals)
- Không tự động gửi đơn đặt hàng, thanh toán hay kết nối API trực tiếp với POS/ERP (KiotViet, Sapo, MISA).
- Không tự ước lượng độ co giãn cầu theo giá (mức thay đổi nhu cầu khi đổi giá/khuyến mãi do người dùng khai báo giả định).
- Không dùng Deep Learning (LSTM/Transformer) và không gọi API LLM bên ngoài (ChatGPT/Gemini).
- Không triển khai cloud đa người dùng / phân quyền đăng nhập (chạy cục bộ).
- Chưa xây dựng giao diện ghép cột tùy ý (Column Mapping) cho mọi định dạng ERP lạ ở bản MVP này *(khung dữ liệu chuẩn được tách lớp để mở rộng dễ dàng ở giai đoạn sau)*.

### 2.3. Phản mục tiêu (Anti-Goals — điều làm dự án thất bại dù toán tính đúng)
- **Giao diện rối như bảng kế toán:** Quá nhiều biểu đồ, số lẻ lê thê, thuật ngữ AI tiếng Anh không có giải thích tiếng Việt.
- **Hộp đen không giải thích được:** Đưa con số nhập hàng nhưng không truy được nguồn hóa đơn, giả định và lý do chọn mô hình.
- **Trễ phản hồi khi kéo giả định:** Chỉnh ngân sách/giá mà phải chờ nhiều giây (lõi ML bắt buộc cache + tách fragment để Bước 3–4 phản hồi < 0,1–0,5 giây).
- **Quảng cáo quá đà / ép AI đoán mã siêu thưa:** Đánh mất tính trung thực học thuật.

---

## 3. Ràng buộc kỹ thuật & Pháp lý (Constraints)

- **Bảo mật & Pháp lý:** Tham khảo Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15. Áp dụng danh sách cột cho phép (whitelist) nghiêm ngặt khi đọc file tải lên — loại bỏ hoàn toàn các cột thừa hoặc định danh cá nhân (tên khách, SĐT, địa chỉ, MST) và thông báo cho người dùng nếu có cột bị loại; toàn bộ dữ liệu và kết quả lưu cục bộ.
- **Chi phí:** 0 đồng phần mềm (100% mã nguồn mở: `Python 3.12`, `pandas`, `numpy`, `scikit-learn`, `ortools`, `openpyxl`, `streamlit`, `plotly`, `pytest`).
- **Giới hạn đường dẫn Windows (`MAX_PATH = 260`):** Máy hiện có `LongPathsEnabled = 0`. Toàn bộ mã nguồn đặt gọn tại `<workspace>\retailpilot_ai\` (< 210 ký tự), và bộ đọc file dùng hàm hỗ trợ đường dẫn dài `\\?\` khi đọc từ thư mục dữ liệu gốc.
- **Thực tế dữ liệu:** 10 tháng đủ (`2026-01`..`2026-10`), `2026-11` chốt `10/11/2026`; chưa có tồn kho, lịch sử nhập và trạng thái hết hàng → tồn kho đầu kỳ mặc định bằng 0 (kèm nút tải file mẫu tồn kho & tải lên để test nhanh).

---

## 4. Các hướng tiếp cận đã cân nhắc & Lựa chọn cuối cùng (Approaches)

### 4.1. Kiến trúc Bước 2 (Dự báo AI)
| Phương án | Mô tả ngắn | Đánh đổi | Trạng thái |
| :--- | :--- | :--- | :--- |
| **Hướng 1:** AI "Biết lượng sức mình" & Giải thích | Phân hạng SKU đủ lịch sử, thi đấu công khai với cơ sở + auto-fallback, giải thích tiếng Việt. | Rất trung thực, khó bị bắt bẻ, nhưng tác động quyết định kinh doanh dừng ở mức an toàn. | Gộp vào Hướng 3 |
| **Hướng 2:** Dự báo 3 mức rủi ro nối thẳng Bước 3 | Xuất 3 mức Thận trọng/Kỳ vọng/Lạc quan, nối thẳng nút chọn phong cách nhập hàng vào OR-Tools. | Tư duy quản trị rủi ro rất nổi bật, nhưng thiếu lớp phân hạng & giải thích dễ bị hỏi độ tin cậy. | Gộp vào Hướng 3 |
| **Hướng 3 (Đã chọn):** Kết hợp Hướng 1 + Hướng 2 | Lấy Hướng 1 làm bộ lọc trung thực & giải thích + Hướng 2 làm đầu ra 3 mức rủi ro nối thẳng vào bài toán tối ưu vốn. | Cần thiết kế giao diện sạch, phân tầng gọn để nhìn 10 giây là hiểu ngay; kỹ thuật vẫn gọn nhẹ. | **ĐÃ CHỌN** |

### 4.2. Nguồn dữ liệu thử nghiệm & Nền tảng ứng dụng
- **Dữ liệu thử nghiệm (Đã chọn):** Xây dựng pipeline làm sạch tự động từ 10 file hóa đơn gốc trong `DỮ LIỆU CHƯA LÀM SẠCH.zip` → xuất **1 bộ dữ liệu chuẩn cố định** đối chiếu khớp 100% với file Excel Vòng 1, đồng thời ứng dụng cho phép tải lên file mới. *(Loại phương án chỉ dùng file đã làm sạch tay vì thiếu bước chứng minh tự động hóa làm sạch.)*
- **Nền tảng giao diện (Đã chọn):** **Python + Streamlit** trong 1 ứng dụng web cục bộ duy nhất, đúng cam kết hồ sơ Vòng 1; tách sạch lõi nghiệp vụ (`src/`) khỏi tầng hiển thị (`app.py`). *(Loại phương án tách FastAPI + React để không lãng phí công sức vận hành 2 server trong Vòng 2.)*

---

## 5. Trải nghiệm người dùng & Phác thảo các màn hình (User Flow & Sketches)

Ứng dụng dùng thanh điều hướng 4 bước (chuyển chế độ mượt, chỉ chạy code của màn hình đang mở để đảm bảo tốc độ phản hồi tức thì) kết hợp Sidebar gọn bên trái. Mọi số lượng SKU trên Sidebar được tính động theo dữ liệu thực tế và trạng thái bật/tắt gộp chữ hoa/thường.

```text
+-----------------------------------------------------------------------------+
|  RETAILPILOT AI  |  Trợ lý Lập kế hoạch Nhập hàng & Mô phỏng Kinh doanh     |
+------------------+----------------------------------------------------------+
| [Nguồn dữ liệu]  | (1) Dữ liệu & Tổng quan  | (2) Dự báo AI                 |
| (•) Dữ liệu chuẩn| (3) Kế hoạch Nhập hàng   | (4) Mô phỏng Kịch bản         |
| ( ) Tải file lên +----------------------------------------------------------+
| [Tải mẫu CSV/XLS]|                                                          |
|                  |   NỘI DUNG MÀN HÌNH ĐANG CHỌN                            |
| [Phạm vi lập KH] |   (Luồng sử dụng: Kiểm tra sổ -> Dự báo -> Tối ưu vốn    |
| • Top 8 mã tiêu  |    -> Mô phỏng kịch bản & giá/khuyến mãi)                |
|   biểu (mẫu V1)  |                                                          |
| • Nhóm ≥8 tháng  |                                                          |
| • Nhóm ≥6 tháng  |                                                          |
|                  |                                                          |
| [Tùy chọn]       |                                                          |
| [ ] Gộp SKU hoa/ |                                                          |
|     thường       |                                                          |
+------------------+----------------------------------------------------------+
```

### Màn hình 1 — Dữ liệu & Tổng quan Kinh doanh *(Khoảnh khắc 1: Minh bạch sổ sách)*
```text
+--------------------+--------------------+--------------------+--------------------+
| GIÁ TRỊ BÁN        | LÃI GỘP ĐỦ GIÁ VỐN | GIAO DỊCH HỢP LỆ   | CẦN XÁC MINH       |
| 8,72 tỷ VND        | 906,9 triệu VND    | 2.411 / 2.470 dòng | 122 dòng (xem chi  |
| (248 ngày)         | (2.350 dòng)       | (963 SKU gốc)      | tiết & lý do)      |
+--------------------+--------------------+--------------------+--------------------+
| [Biểu đồ cột + đường: Doanh thu & Lãi gộp theo tháng T1..T10 | T11 gắn cờ chưa đủ]|
+-----------------------------------------+-----------------------------------------+
| CẢNH BÁO CHẤT LƯỢNG DỮ LIỆU             | BẢNG NGOẠI LỆ (122 DÒNG TRUY VẾT)       |
| • 18 dòng bán dưới giá vốn              | File | Dòng | SKU | Giá trị | Lý do     |
| • 1 dòng biên lãi >75% (DXI60: 92,1%)   | (1)  | 148  | ... | ...     | Nghi trùng|
| • 4 cặp SKU khác hoa/thường             | (10) | 122  | ... | ...     | Thiếu ngày|
+-----------------------------------------+-----------------------------------------+
```

### Màn hình 2 — Dự báo Nhu cầu AI *(Khoảnh khắc 2: Trung thực, Thi đấu công khai & 3 mức rủi ro)*
```text
+-----------------------------------------------------------------------------+
| PHÂN HẠNG ĐỘ SẴN SÀNG SKU (T1–T10 | +9 mã mới phát sinh riêng ở T11)        |
| [Nhóm A: 31 mã bán đều -> Đủ học AI] [Nhóm B: 270 mã thưa -> Cơ sở (tra cứu)]|
| [Nhóm C: 653 mã chỉ bán 1 tháng -> Tách riêng, không ép AI đoán]            |
+-----------------------------------------------------------------------------+
| BẢNG THI ĐẤU KIỂM THỬ QUÁ KHỨ (T7–T10, thuần ngoài mẫu, 0% rò rỉ tương lai) |
| Phương pháp       | Sai lệch TB (MAE) | % Lệch tổng (WAPE) | Ghi chú        |
| RF-Residual (AI)  | 26,31 đv          | 68,97%             | Thắng cơ sở    |
| Trung bình 3T (V1)| 27,51 đv          | 72,13%             | Mốc đối chiếu  |
+-----------------------------------------------------------------------------+
| DỰ BÁO TRỌN THÁNG KỲ TỚI (2026-11) — NHÓM A (kèm cột tham chiếu 10 ngày T11)|
| Mã hàng | Mô hình chọn | Thận trọng | Kỳ vọng | Lạc quan | WAPE | T11(10ng) |
+-----------------------------------------------------------------------------+
| [Chọn 1 mã hàng -> Biểu đồ Thực tế vs Dự báo + Hộp giải thích tiếng Việt]   |
| [Mục thu gọn: Tra cứu 270 mã Nhóm B (cơ sở + cảnh báo) & 653 mã Nhóm C]     |
+-----------------------------------------------------------------------------+
```

### Màn hình 3 — Kế hoạch Nhập hàng Tối ưu *(Nối Bước 2 → OR-Tools & Duyệt đơn)*
```text
+-----------------------------------------------------------------------------+
| Ngân sách (VND): [ 75.000.000 ]   Nguồn nhu cầu: (•) Dự báo AI (Tab 2)      |
|                                                  ( ) Trung bình 3T (V1)     |
| Phong cách nhập (khóa khi chọn V1): ( ) An toàn  (•) Cân bằng  ( ) Tăng trưởng
| Tồn kho đầu kỳ: [Tải mẫu tồn kho (.xlsx)] [Tải lên tồn kho] [Đặt lại = 0]   |
+-----------------------------------------------------------------------------+
| SO SÁNH OR-TOOLS (TỐI ƯU TOÀN CỤC) vs GREEDY (VÒNG 1)                       |
| Lãi gộp: 22,02 tr (+129.521 đ) | Vốn dư: 40.270 đ (giảm từ 3,52 tr)         |
| [!] Cảnh báo mã biên lãi âm (nếu có): OR-Tools tự đặt gợi ý nhập = 0        |
+-----------------------------------------------------------------------------+
| BẢNG 1: KHAI BÁO TỒN KHO ĐẦU KỲ    |  BẢNG 2: DUYỆT & CHỈNH TAY "CHỐT NHẬP" |
| (Nếu sửa tay vượt ngân sách / nhập mã lỗ -> bật cảnh báo đỏ, vẫn cho xuất)  |
| [Đặt lại theo gợi ý MIP] [Xuất đơn nhập (.xlsx/.csv)] [Lưu kiểm toán (.json)]
+-----------------------------------------------------------------------------+
```

### Màn hình 4 — Mô phỏng Kịch bản & Giá/Khuyến mãi *(Khoảnh khắc 3: Decision Sandbox)*
```text
+-----------------------------------------------------------------------------+
| Kịch bản mẫu demo nhanh (1 chạm):                                           |
| [Mẫu V1: 90tr vs 45tr sốc giá] [Bẫy tiền lẻ: 75tr] [Sốc giá cứu lỗ: 90tr]   |
| Bộ giải: (•) OR-Tools MIP (V2)   ( ) Greedy (đối chiếu V1)                  |
+--------------------------------------+--------------------------------------+
| KỊCH BẢN A (CƠ SỞ)                   | KỊCH BẢN B (THAY ĐỔI / KHUYẾN MÃI)   |
| Ngân sách: [ 90.000.000 ]            | Ngân sách: [ 45.000.000 ]            |
| Phong cách: [ Cân bằng ]             | Phong cách: [ Cân bằng ]             |
| Giá vốn: [ 0% ] | Giá bán: [ 0% ]    | Giá vốn: [+5% ] | Giá bán: [-5% ]    |
| Nhu cầu: [ 0% ]                      | Nhu cầu: [+20% ]                     |
+--------------------------------------+--------------------------------------+
| BẢNG SO SÁNH KPI SONG SONG (A vs B vs Chênh lệch) + BIỂU ĐỒ SO SÁNH         |
| • Vốn mua bổ sung  • Giá trị bán  • Lãi gộp  • Biên lãi gộp                 |
| • Tỷ lệ đáp ứng    • Số đơn vị thiếu  • Ngân sách còn lại  • Tuân thủ 100%  |
| [!] Cảnh báo tự động nếu có mã bị đảo thành bán lỗ ở Kịch bản A hoặc B      |
| [Lưu bản chụp kiểm toán so sánh (.json)]                                    |
+-----------------------------------------------------------------------------+
```

---

## 6. Kiến trúc hệ thống & Quy chuẩn kỹ thuật chi tiết

### 6.1. Cấu trúc thư mục (`retailpilot_ai/`)
```text
retailpilot_ai/
├── docs/specs/2026-11-21-retailpilot-ai-design.md
├── data/
│   └── processed/                    # Bộ dữ liệu chuẩn đã chốt (.xlsx/.csv + báo cáo đối chiếu)
├── audit_logs/                       # Bản chụp JSON các kịch bản đã chạy để tái tạo
├── scripts/
│   └── build_clean_dataset.py        # Chạy cleaner trên 10 file gốc -> chốt bộ dữ liệu chuẩn
├── src/
│   ├── __init__.py
│   ├── config.py                     # Hằng số, ngưỡng cảnh báo, 3 preset demo, long-path Windows
│   ├── cleaner.py                    # Nạp 10 file thô / ZIP / file chuẩn, lọc 3 tầng, tách 122 ngoại lệ
│   ├── analytics.py                  # KPI kinh doanh, phân hạng SKU (A/B/C + T11 mới), cảnh báo
│   ├── forecasting.py                # Feature engineering không rò rỉ, Backtest, Auto-Fallback, 3 mức rủi ro, giải thích VI
│   ├── optimizer.py                  # Validation chuẩn Sheet 06, Greedy V1, OR-Tools MIP V2, tính KPI & Soft Override
│   └── simulator.py                  # Chạy song song Kịch bản A vs B, giá/khuyến mãi, xuất audit JSON
├── tests/
│   ├── test_cleaner.py
│   ├── test_forecasting.py
│   ├── test_optimizer.py
│   └── test_simulator.py
├── app.py                            # Giao diện Streamlit (tầng hiển thị mỏng, dùng cache + fragment)
├── requirements.txt
└── README.md
```

### 6.2. Quy tắc làm sạch & Hợp đồng dữ liệu *(đã rà khớp 100% file thô & Vòng 1)*
- **Đọc file hóa đơn thô (`cleaner.py`):**
  - Tự dò dòng tiêu đề chứa `Mặt hàng` và `Số lượng` (bỏ dòng tổng cộng phía trên như dòng 2 ở các file gốc); lấy các dòng bên dưới có `Mặt hàng` không rỗng (loại `Tổng cộng`, `Dòng kiểm tra`) và `Số lượng` là số.
  - Chuẩn hóa ô lỗi Excel (`#N/A`, `#DIV/0!`, `#VALUE!`, `#REF!`) thành `NaN`; làm sạch ký tự điều khiển `_x000D_\n`, soft hyphen `\xad` và khoảng trắng thừa; giữ nguyên số hóa đơn dạng chuỗi chuẩn hóa (tránh mất số 0 đầu như `'0000233'` ở file 6).
  - Chuyển ngày Excel serial và `dd/mm/yyyy` về `YYYY-MM-DD`; không suy đoán ngày thiếu.
  - Chỉ áp dụng quy tắc chưa đủ tháng (`max_date.day < 25 -> is_complete_period = False`) cho **tháng lịch cuối cùng** trong bộ dữ liệu (an toàn với các tháng thấp điểm giữa năm).
- **Lọc 3 tầng & Tách ngoại lệ (`transactions_clean` và `transactions_exceptions`):**
  - Điều kiện doanh thu ban đầu: ngày hợp lệ, `quantity > 0`, `unit_price > 0`, `revenue > 0`, sai lệch phép nhân `|revenue - quantity * unit_price| <= max(1 VND, 0.001% * revenue)`.
  - Tách trùng **sau bước lọc doanh thu ban đầu** (`2.412 -> 2.411`) theo khóa đầy đủ `(source_file, date, invoice_id_norm, sku, product_name_clean, unit_clean, quantity, unit_price, revenue, unit_cost)` với `keep='first'` *(bảo toàn 2 dòng 263–264 hợp lệ ở File 10 chỉ khác tên sản phẩm `PHI 49` vs `PHI 60`, đồng thời tách chính xác dòng 148 File 1 trùng dòng 144)*.
  - Mã lý do ngoại lệ bao gồm đầy đủ: `THIEU_NGAY`, `THIEU_DON_GIA`, `THANH_TIEN_KHONG_DUONG`, `SO_LUONG_KHONG_DUONG`, `SAI_LECH_PHEP_NHAN`, `THIEU_MA_HANG`, `THIEU_GIA_VON`, `GIA_VON_BANG_0`, `THIEU_SO_HOA_DON`, `NGHI_TRUNG_LAP`.
  - Bảng `transactions_exceptions` lưu đủ 3 cờ phạm vi (`included_in_clean`, `use_for_sku`, `use_for_profit`) để phân biệt 63 dòng còn dùng một phần và 59 dòng loại hoàn toàn khỏi tập phân tích.
  - Cờ cảnh báo chất lượng dữ liệu (`warning_flags`): `BAN_DUOI_GIA_VON` (`gross_profit < 0`), `BIEN_LAI_BAT_THUONG` (`gross_margin_pct > 0.75`, bắt chính xác `DXI60` ở 92,1%), `GIA_VON_BANG_0` (`unit_cost == 0`).
- **Tải lên file tùy chỉnh & Hạ cấp an toàn (Graceful Degradation):** Hỗ trợ nhiều file thô `.xlsx`, file `.zip`, workbook Vòng 1, hoặc CSV/XLSX theo file mẫu chuẩn tải về từ Sidebar. Nếu file tải lên có `< 6` tháng đủ (Nhóm A trống) → tự động bỏ qua vòng thi ML, thông báo rõ tiếng Việt và dùng dự báo cơ sở. Nếu thiếu cột `unit_cost` → vẫn chạy Tab 1 & Tab 2 bình thường, tạm khóa tối ưu lãi ở Tab 3–4 kèm hướng dẫn rõ.

### 6.3. Quy tắc Dự báo AI (Bước 2 — Chống rò rỉ tuyệt đối) *(Quyết định kỹ thuật đề xuất)*
- **Tính nhất quán & Tái lập:** Cố định `random_state = 42` cho toàn bộ mô hình `scikit-learn`.
- **Chống rò rỉ dữ liệu theo từng fold (`t ∈ {7, 8, 9, 10}`):**
  - Tập huấn luyện Global Panel (`>= 3 tháng có đơn`), `active_rate`, `price_log` và toàn bộ đặc trưng độ trễ/cấu trúc hóa đơn (`lag_1..3`, `ma_3`, `med_3`, `std_3`, `exp_mean`, `exp_med`, `n_tx`, `tx_ma3`, `tx_exp_mean`, `lumpiness_3`, `avg_order_size_3`, `spike_ratio`) đều được tính **strictly trên các tháng `< t`**.
  - Định nghĩa `Exp-Mean` = trung bình tích lũy các tháng trước (`expanding mean`).
  - Định nghĩa `RF-Residual`: học tỷ số log $r_t = \log\frac{y_t + 1}{\text{MA3}_t + 1}$ (an toàn cả khi `MA3 = 0`), dự báo $\hat{y}_t = \max(0, (\text{MA3}_t + 1)e^{\hat{r}_t} - 1)$.
- **Bảng thi đấu & Chọn mô hình theo từng SKU:**
  - Bảng thi đấu ở Tab 2 báo cáo trung thực **5 mô hình thuần ngoài mẫu** (`RF-Residual`, `RF-log1p`, `GBDT-L1`, `MA-3`, `Exp-Mean`) trên kỳ kiểm thử `T7–T10` (không báo cáo số bị thiên lệch chọn trong mẫu).
  - Để chốt dự báo cho kỳ tới (`2026-11`), mỗi SKU thuộc Nhóm A so sánh mô hình ML tổng thể tốt nhất (theo WAPE toàn nhóm) với phương pháp cơ sở tốt nhất (`MA-3` vs `Exp-Mean`) dựa trên WAPE riêng của SKU ở `T7–T10` *(nếu tổng thực tế kỳ kiểm thử = 0 thì so sánh MAE và ưu tiên fallback về cơ sở)*.
- **Tính 3 mức rủi ro (`Thận trọng / Kỳ vọng / Lạc quan`):**
  - Neo `Kỳ vọng` vào dự báo điểm của mô hình thắng cho SKU đó.
  - Tính biên dưới (`Thận trọng`) và biên trên (`Lạc quan`) từ phân vị sai số thực nghiệm quá khứ (`T7–T10`) kết hợp độ phân tán các cây con (khi RF thắng) hoặc sai số tuyệt đối trung vị lịch sử (khi dùng cơ sở / GBDT), luôn kẹp `>= 0` và đảm bảo đơn điệu `Thận trọng <= Kỳ vọng <= Lạc quan`.
- **Giải thích tiếng Việt cục bộ:** Hàm sinh giải thích quy tắc dựa trên chẩn đoán từng SKU `(nhóm, mô hình chọn, WAPE AI vs cơ sở, độ đột biến đơn hàng lumpiness_3 / spike_ratio, biên độ khoảng rủi ro)`.

### 6.4. Quy tắc Tối ưu, Mô phỏng & Hiệu năng UI (Bước 3–4) *(Quyết định kỹ thuật đề xuất)*
- **Khớp tuyệt đối Vòng 1:**
  - Giá bán & giá vốn tham chiếu của mỗi SKU = **trung vị trên toàn bộ dòng `use_for_profit == True`** (bao gồm cả tháng 11, khớp Sheet 04 & 06). Các SKU không có dòng giá vốn dương (VD: `CFV102AKM`) bị loại khỏi bài toán tối ưu kèm nhãn `THIEU_GIA_VON_THAM_CHIEU`.
  - Làm tròn nhu cầu 2 bước khớp Sheet 06: `D_base = ceil(round(forecast, 9))`, rồi `D_scen = ceil(round(D_base * (1 + demand_delta), 9))`.
  - Danh sách `"Top 8 mã tiêu biểu"` được xác định động theo quy tắc Sheet 04–05 *(Top 8 SKU theo số tháng hoạt động đủ T1–T10 giảm dần, rồi doanh thu giảm dần)* — khớp chính xác 8 mã Vòng 1 và chạy được cả trên file upload mới.
- **Công thức KPI & Tồn kho đầu kỳ (khớp Sheet 06):**
  - Kiểm tra đầu vào hợp lệ: `budget >= 0`, `cost_delta > -1.0`, `price_delta >= -1.0`, `demand_delta >= -1.0`, `opening_stock` là số nguyên `>= 0`, `unit_cost > 0`, `unit_price >= 0`. Nếu vi phạm → trả trạng thái `"KIỂM TRA LẠI"` kèm thông báo lỗi cụ thể.
  - Với mọi phương án `x_i` (kể cả khi `p_adj <= c_adj` mà tồn kho đầu kỳ `s_i > 0`): `x_i = 0` ở OR-Tools MIP, `sold_i = min(D_i, s_i + x_i)`, `purchase_cap_i = x_i * c_adj`, `revenue_i = sold_i * p_adj`, `gross_profit_i = sold_i * (p_adj - c_adj)`, `unmet_i = D_i - sold_i`, `fill_rate = sum(sold) / sum(D)` (`0%` nếu `sum(D) == 0`).
- **Độ chính xác bộ giải OR-Tools MIP vs Greedy V1:**
  - OR-Tools (`SCIP`, fallback `CBC`) đặt `relative_mip_gap = 0.0`, giải 2 giai đoạn tuần tự *(Giai đoạn 1: tối đa hóa chính xác tổng lãi $Z^*$; Giai đoạn 2: tối đa hóa $\sum x_i$ sao cho lãi $\ge Z^* - 10^{-4}$)* và hậu kiểm `sum(c_i * x_i) <= budget`. Tự chặn `x_i = 0` khi `p_adj <= c_adj` và bật cờ `BIEN_LAI_AM`.
  - Greedy V1 sắp xếp ổn định theo `(-(p-c)/c, -(p-c), c, sku)` và giữ hành vi Sheet 06 (không tự chặn mã lỗ) để đối chiếu trực quan lợi ích của OR-Tools MIP.
- **3 Kịch bản mẫu demo nhanh ở Tab 4 (đã chốt thông số):**
  1. `Mẫu V1: 90tr vs 45tr sốc giá`: Top 8 mã, nhu cầu Baseline V1, tồn 0; A (`90M`, `0%/0%/0%`) vs B (`45M`, giá vốn `+5%`, giá bán `-5%`, cầu `+20%`).
  2. `Bẫy tiền lẻ: 75tr (MIP vs Greedy)`: Top 8 mã, nhu cầu Baseline V1, tồn 0, ngân sách `75M`, `0%/0%/0%` — so trực diện OR-Tools MIP (+129.521 VND lãi, vốn dư 40k) vs Greedy (vốn dư 3,52 triệu).
  3. `Sốc giá cứu lỗ: 90tr`: Top 8 mã, nhu cầu Baseline V1, tồn 0, ngân sách `90M`, giá vốn `+5%`, giá bán `-5%`, cầu `+20%` — minh họa `AC989VNBW1` lỗ `-127.678 VND/bộ`, OR-Tools tự chặn và tránh lỗ `+1.021.422 VND` so với Greedy V1.
- **Hiệu năng UI & Truy vết Audit JSON:**
  - Dùng điều hướng chuyển view (chỉ thực thi màn hình đang mở) + `@st.fragment` cho vùng tương tác Tab 3–4; khóa `@st.cache_data` theo `(file_sha256, config_tuple)`.
  - Tách riêng bảng nhập `Tồn kho đầu kỳ` và bảng sửa tay `Chốt nhập`, có nút `"Đặt lại theo gợi ý MIP"`.
  - Mọi bản chụp kiểm toán lưu tại `audit_logs/<timestamp>_<slug>.json` gồm: `schema_version`, `data_sha256`, `config`, `scenarios`, `per_sku_plan`, `kpis`, `manual_override`, `budget_compliant`, `solver_meta` (kèm nút tải về).
- **Phần để lại cho giai đoạn lập kế hoạch & cài đặt (Builder):** Chi tiết CSS/bảng màu trên Streamlit, định dạng từng biểu đồ Plotly, bố cục sheet khi xuất file Excel đơn hàng, và cấu trúc fixture trong `pytest`.

---

## 7. Tiêu chí nghiệm thu (Acceptance Criteria)

1. Chạy `scripts/build_clean_dataset.py` từ `DỮ LIỆU CHƯA LÀM SẠCH.zip` tạo ra bộ dữ liệu chuẩn khớp **100%** với `DỮ LIỆU THỰC TẾ - RETAILPILOT AI.xlsx`: `2.411` dòng hợp lệ, doanh thu `8.715.979.882,31 VND`, `2.350` dòng lãi gộp `906.865.241,99 VND`, `122` dòng ngoại lệ.
2. Màn hình Dự báo AI hiển thị phân hạng SKU đầy đủ (`31 + 270 + 653 + 9 = 963`), bảng thi đấu MAE & WAPE thuần ngoài mẫu (0% rò rỉ), nhãn `AI` vs `Fallback cơ sở`, 3 mức dự báo đơn điệu cho kỳ `2026-11` kèm cột tham chiếu 10 ngày đầu T11, và giải thích tiếng Việt cục bộ.
3. Tái tạo khớp **100%** kết quả Sheet 06 (90 triệu & 45 triệu) khi bật chế độ Baseline V1 + Greedy; đồng thời chứng minh OR-Tools MIP cho lãi gộp ≥ Greedy trên mọi mức ngân sách và chặn 100% mã biên lãi âm.
4. Sửa tay vượt ngân sách ở Tab 3 kích hoạt cảnh báo đỏ trung thực và ghi dấu `manual_override: true` trong Audit JSON; thay đổi ≥ 2 tham số ở Tab 4 cập nhật so sánh A vs B < 0,5 giây.
5. `pytest` vượt qua 100% toàn bộ bộ kiểm thử (đối chiếu làm sạch V1, không rò rỉ ML, đơn điệu 3 mức, vốn = 0, vốn < giá 1 đơn vị, tồn kho lẻ, giảm cầu > 100%, và 100% ca hợp lệ tuân thủ ngân sách).
