# BÁO CÁO TỔNG THỂ DỰ ÁN RETAILPILOT AI
**Nền tảng hỗ trợ ra quyết định nhập hàng, phân bổ vốn và mô phỏng kinh doanh ứng dụng Trí tuệ Nhân tạo (Hybrid AI: Machine Learning + Google OR-Tools MIP + LLM Copilot)**

---

## 1. Tổng quan Nghiệp vụ & Bài toán Kinh doanh

### 1.1. Bối cảnh thực tế của doanh nghiệp bán lẻ
Trong ngành bán lẻ thiết bị vệ sinh, vật liệu xây dựng, điện nước và phụ tùng (SME/đại lý phân phối), chủ doanh nghiệp thường xuyên đối mặt với **3 điểm nghẽn lớn nhất**:

1. **Dữ liệu lịch sử bán hàng nhiễu và tiềm ẩn thất thoát:**
   - File Excel xuất từ phần mềm bán hàng hoặc sổ tay kế toán thường lẫn dòng `TỔNG CỘNG`, dòng kiểm tra, lỗi công thức (`#N/A`, `#DIV/0!`), mã hàng gõ lúc chữ hoa lúc chữ thường (`K027C` vs `k027c`), hoặc khuyết giá vốn.
   - Nhân viên bán hàng chiết khấu quá tay dẫn tới **bán dưới giá vốn (lãi gộp âm)** hoặc nhập sai đơn vị tính khiến biên lãi nhảy vọt bất thường (`> 75%`) mà chủ tiệm không phát hiện kịp.
   - File xuất thô có thể chứa thông tin cá nhân khách hàng (SĐT, tên, địa chỉ) gây rủi ro lộ lọt dữ liệu cá nhân theo **Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15**.
2. **Dự báo nhu cầu nhập hàng theo cảm tính:**
   - Danh mục hàng hóa có độ phân hóa cực mạnh: một nhóm nhỏ mã chủ lực bán đều hàng tháng (**Nhóm A**), trong khi hàng trăm mã khác chỉ bán lắt nhắt theo công trình (**Nhóm B, C**).
   - Nếu áp một công thức trung bình cộng cho toàn bộ danh mục thì chậm nhạy với xu hướng mới; ngược lại nếu ép AI đoán mò trên những mã chỉ bán 1–2 lần/năm thì sẽ gây ảo giác dự báo và tồn kho chết.
3. **Bài toán chia vốn khi ngân sách bị giới hạn (Capital Allocation):**
   - Mỗi kỳ nhập hàng, số tiền mặt khả dụng trong két (ví dụ **45 – 90 triệu đồng**) thường thấp hơn tổng nhu cầu nhập hàng.
   - Phương pháp xếp hạng tham lam truyền thống (**Greedy** — mã nào tỷ suất lãi/vốn cao nhất thì mua kịch trần trước) mắc **2 điểm mù nghiêm trọng**:
     - *Bẫy tiền lẻ (Idle Cash Trap):* Dồn hết tiền vào mã đắt tiền ở đầu bảng rồi để dư vài triệu đồng tiền mặt không đủ mua tiếp, làm mất cơ hội sinh lời của các mã mệnh giá vừa phải.
     - *Không tự khóa lỗ khi thị trường sốc giá:* Khi giá nhập tăng và giá bán phải giảm để giữ khách, một số mã chủ lực bị đảo chiều sang **biên lợi nhuận âm (càng nhập càng lỗ)**.

> [!IMPORTANT]
> **Triết lý cốt lõi của RetailPilot AI:** Vận hành theo chuỗi quyết định kiểm soát chặt chẽ **ML dự báo → OR-Tools tối ưu → Python kiểm chứng → Người dùng xác nhận → LLM diễn giải tùy chọn**, từ **1 file lịch sử bán hàng chuẩn 9 cột**:
> 1. **Làm sạch & Kiểm toán chuẩn mực (Deterministic Data Governance):** Truy vết 100% dòng ngoại lệ, tách rạch ròi 3 cờ tường minh (`use_for_revenue`, `use_for_sku`, `use_for_profit`), hỗ trợ định dạng số/tiền tệ VN/Quốc tế (`parse_number`), chiết khấu/VAT, cách ly chờ xác nhận dòng nghi trùng, và tự động cắt bỏ cột ngoài danh mục chuẩn (như cột PII khách hàng, `Mã số thuế`).
> 2. **Dự báo Lượng bán Dự kiến Nhân quả (Zero-Selection-Leakage Walk-forward ML + Per-SKU Auto-Fallback):** Chỉ đánh giá trên tập SKU đạt đủ ngưỡng lịch sử **trước** từng kỳ mục tiêu (`_eligible_skus_before_period`), đếm đúng số hóa đơn duy nhất (`invoice_id`), và kiểm định độc lập ngoài thời gian (`T07–T09` chọn mô hình → `T10` chấm mù trên `21` SKU nhân quả).
> 3. **Tối ưu Hóa Lãi gộp Mô phỏng & Quản trị Phê duyệt 3 Tầng (OR-Tools MIP + FIFO + Optional LLM Copilot):** Bộ giải quy hoạch nguyên `OR-Tools MIP` báo rõ chứng nhận nghiệm (`OPTIMAL / FEASIBLE / REPAIRED_FEASIBLE / FALLBACK`), định giá vốn tồn đầu kỳ theo **FIFO**, đối chiếu công bằng với `Safe Greedy`, gắn dấu phê duyệt 3 tầng (`BẢN NHÁP → BẢN MÔ PHỎNG → BẢN ĐỀ XUẤT → ĐÃ PHÊ DUYỆT`) và giữ LLM ở vai trò diễn giải tùy chọn có bảo vệ khóa API và che giá vốn khi gọi Cloud.

---

## 2. Kiến trúc Tổng thể & Cấu trúc Thư mục Dự án

### 2.1. Sơ đồ luồng dữ liệu & kiến trúc hệ thống *(chuẩn 3 tệp đầu vào KiotViet)*

> Sơ đồ vector độ phân giải cao và tài liệu kiến trúc chi tiết nằm tại [retailpilot-ai-architecture.svg](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/docs/architecture/retailpilot-ai-architecture.svg) và [retailpilot-ai-architecture.md](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/docs/architecture/retailpilot-ai-architecture.md).

```mermaid
flowchart TB
    subgraph INPUT["Tầng 1 · 3 tệp đầu vào chuẩn (outputs/retailpilot-kiotviet-demo-chuan/)"]
        F1["01_hoa_don_chi_tiet.xlsx<br/>Lịch sử bán hàng 9 cột · 2.411 dòng"]
        F2["02_danh_sach_hang_hoa_ton_kho.xlsx<br/>Tồn có thể bán · Hàng đang về · 997 SKU"]
        F3["03_dieu_kien_nhap_hang.xlsx<br/>Báo giá NCC · Pack · MOQ · Lead Time"]
    end

    subgraph LOCAL["Vùng xử lý cục bộ 100% (Local Python · Luật BVDLCN 91/2025)"]
        CL["Tầng 2a: Làm sạch & Cắt PII (src/cleaner.py)<br/>Parser VN/US · 3 cờ tường minh · SHA-256"]
        PI["Tầng 2b: Đối chiếu 3 tệp (src/planning_inputs.py)<br/>Khớp Chi nhánh · Ngày chốt tồn · SKU/ĐVT"]
        AN["Tầng 3a: Phân tích & Bắt bệnh (src/analytics.py)<br/>Tách kỳ chưa đủ T11 · Phân tầng A/B/C"]
        FC["Tầng 3b: Dự báo ML Nhân quả (src/forecasting.py)<br/>Chặn xung đột ĐVT & kỳ đứt · 18 đặc trưng < t<br/>Walk-forward 5 mô hình · Auto-Fallback · 3 kịch bản"]
        PC["Tầng 4a: PurchaseContext (src/simulator.py)<br/>Hợp nhất Tồn + Hàng về kịp kỳ + Lead Time + Trọn/Giữa kỳ"]
        OPT["Tầng 4b: Google OR-Tools MIP & What-If A/B<br/>(src/optimizer.py · src/simulator.py)<br/>2 pha Gap=0.0 · FIFO · Pack/MOQ · Chặn lãi âm · Soft Override"]
    end

    subgraph EXP["Tầng 5–7 · Giao diện, Phê duyệt & Copilot"]
        UI["Giao diện Web & Nguyên mẫu<br/>app.py (Streamlit 5 bước) · prototype/ (Blue Slate 6 trang)"]
        GOV["Phê duyệt 3 tầng & Kiểm toán<br/>NHÁP → MÔ PHỎNG → ĐỀ XUẤT → ĐÃ DUYỆT<br/>Xuất Excel/CSV · audit_logs/*.json"]
        COP["Cố vấn Hybrid Copilot (src/copilot.py)<br/>Parser VI · Live MIP · Cổng LLM Opt-in<br/>(Xem trước · Ẩn giá vốn · Chống Prompt Injection)"]
    end

    F1 --> CL
    F2 --> PI
    F3 --> PI
    CL --> PI
    CL --> AN
    CL --> FC
    AN --> FC
    PI --> PC
    AN --> PC
    FC --> PC
    PC --> OPT
    AN --> UI
    FC --> UI
    OPT --> UI
    OPT --> GOV
    PC --> COP
    OPT --> COP
    COP --> UI
```

### 2.2. Cấu trúc cây thư mục mã nguồn (`retailpilot_ai/`)

| Đường dẫn file | Vai trò trong hệ thống |
| :--- | :--- |
| [app.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/app.py) | Ứng dụng giao diện chính trên Streamlit (~2.730 dòng): hệ thống thiết kế *Sổ cái Sứ Ấm*, quản lý trạng thái khởi động trắng, tùy chọn kiểm toán nâng cao, quy trình phê duyệt 3 tầng và toàn bộ 5 màn hình nghiệp vụ. |
| [config.toml](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/.streamlit/config.toml) | Cấu hình theme sáng Warm Porcelain (`#F7F5F0` nền, `#F0ECE4` sidebar, `#0F5C5C` màu nhấn Deep Ceramic Teal, `#1C1917` chữ than ấm). |
| [config.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/config.py) | Hằng số hệ thống, ngưỡng kiểm toán, danh sách trắng 9 cột chuẩn (`CUSTOMER_INPUT_COLUMNS`) + cột chiết khấu/VAT/mã giao dịch tùy chọn, kịch bản mẫu (`DEMO_PRESETS`) và xử lý đường dẫn dài Windows (`\\?\`). |
| [cleaner.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/cleaner.py) | Động cơ nạp file (`.xlsx`/`.csv`/`.zip`), parser số/tiền tệ VN/Quốc tế (`parse_number`), lọc bỏ cột PII, 3 cờ tường minh (`use_for_revenue`, `use_for_sku`, `use_for_profit`), cách ly chờ xác nhận dòng nghi trùng, hỗ trợ chiết khấu/VAT, tạo mã băm `SHA-256`. |
| [analytics.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/analytics.py) | Tổng hợp doanh thu/lãi gộp theo tháng dựa trên `use_for_revenue`/`use_for_profit`, nhận diện kỳ chưa đủ ngày, phân tầng độ dày lịch sử SKU (`Nhóm A/B/C/T11_ONLY`), phát hiện giao dịch bán lỗ & biên lãi dị biệt. |
| [forecasting.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/forecasting.py) | Động cơ Học máy Global Panel vector hóa (17 đặc trưng dịch trễ `< t` + `period_idx`), đếm đúng hóa đơn duy nhất, chọn SKU nhân quả (`_eligible_skus_before_period` chống selection leakage), Holdout độc lập `T07–T09 → T10`, `Auto-Fallback`, 3 kịch bản độ nhạy. |
| [optimizer.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/optimizer.py) | Bộ giải tối ưu nhập hàng: `Google OR-Tools MIP` 2 pha (giới hạn tổng thời gian, chứng nhận `OPTIMAL / FEASIBLE / REPAIRED_FEASIBLE / FALLBACK`, định giá vốn tồn đầu kỳ theo FIFO, chặn trùng SKU), đối chứng công bằng `Safe Greedy` + `Greedy V1` và `Soft Override`. |
| [simulator.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/simulator.py) | Động cơ so sánh song song Kịch bản A vs B, đóng dấu quản trị phê duyệt 3 tầng (`compute_approval_stamp`, mặc định `False` mọi cờ xác nhận), xuất Excel/CSV và biên bản kiểm toán JSON (`audit_logs/`). |
| [copilot.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/copilot.py) | Động cơ Hybrid AI Copilot tùy chọn: bóc tách câu hỏi tiếng Việt (hỗ trợ `"hạ giá"`, `"phần trăm"`, phân số vốn), tách luồng hỏi đáp không chạy solver thừa, bảo mật `urlparse/ipaddress`, truyền khóa Gemini qua header `x-goog-api-key`, che giá vốn & cách ly prompt injection. |
| [customer_sales_input_demo.xlsx](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/data/customer_sales_input_demo.xlsx) | File dữ liệu lịch sử bán hàng chuẩn 9 cột (2.470 dòng ứng viên → 2.411 dòng đủ điều kiện doanh thu, tổng giá trị bán ghi nhận `8.715.979.882 đ`). |
| `tests/test_*.py` | Bộ **42 bài kiểm thử tự động (`pytest`, 7 tệp)** bao phủ làm sạch, parser tiền VN, chống selection leakage, đếm hóa đơn, vét cạn Brute-Force nghiệm MIP, FIFO, đóng dấu 3 tầng, bảo mật SSRF/key-leak Copilot và smoke test cả 5 màn hình. |

---

## 3. Chi tiết Kỹ thuật Từng Module Backend (`src/`)

### 3.1. Cấu hình Trung tâm — [config.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/config.py#L1-L165)
- **Quy chuẩn 9 cột đầu vào của doanh nghiệp (`CUSTOMER_INPUT_COLUMNS`):**
  1. `Ngày giao dịch`
  2. `Số hóa đơn`
  3. `Mã sản phẩm (SKU)`
  4. `Tên sản phẩm`
  5. `ĐVT`
  6. `Số lượng`
  7. `Đơn giá bán (VND)`
  8. `Thành tiền (VND)`
  9. `Giá vốn (VND)`
- **Ngưỡng thuật toán cố định (`RANDOM_STATE = 42`):**
  - `HIGH_MARGIN_THRESHOLD = 0.75` (cảnh báo khi biên lãi gộp `> 75%`, ví dụ mã `DXI60` biên `92,1%`).
  - `INCOMPLETE_MONTH_DAY_CUTOFF = 25` (nếu tháng cuối cùng trong dữ liệu có ngày lớn nhất `< 25`, ví dụ tháng `2026-11` chỉ mới chốt đến `2026-11-10`, hệ thống tự động gắn cờ `is_complete_period = False` để tách khỏi tập huấn luyện ML).
  - `TIER_A_MIN_MONTHS = 6` (chỉ những mã phát sinh bán ở ít nhất 6 tháng đủ mới đưa vào dự báo ML và lập kế hoạch nhập hàng).
  - `MULTIPLICATION_ABS_TOL = 1.0` VND và `MULTIPLICATION_REL_TOL = 0.00001` (`0,001%`) để kiểm tra sai lệch phép nhân `Số lượng × Đơn giá bán ≈ Thành tiền`.
- **Hàm `to_long_path(path)`:** Tự động gắn tiền tố `\\?\` trên Windows khi đường dẫn thư mục vượt ngưỡng `MAX_PATH = 260` ký tự.

---

### 3.2. Động cơ Làm sạch & Bảo vệ Dữ liệu Cá nhân — [cleaner.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/cleaner.py#L35-L780)
1. **Nhận diện dòng tiêu đề động, Parser Tiền tệ VN/Quốc tế & Cắt bỏ cột PII (`parse_number`, `_extract_candidates_from_rows`):**
   - Quét từng dòng trong sheet Excel/CSV để tìm dòng tiêu đề thật (bỏ qua dòng tên công ty/địa chỉ ở đầu file).
   - **Parser số/tiền tệ có cấu hình locale (`parse_number(val, locale="auto"|"vn"|"us")`):** Đọc chính xác cả định dạng Việt Nam (`"1.000.000"`, `"1,5"`, `"1.250.000,50 đ"`) lẫn Quốc tế (`"1,000,000"`, `"1,250.50 VND"`), đồng thời gắn cờ cảnh báo `DINH_DANG_SO_MO_HO` cho chuỗi 3 chữ số mơ hồ như `"150.000"` ở chế độ tự động thay vì đoán ngầm.
   - Áp dụng **Danh sách trắng (`CANONICAL_COLUMN_ALIASES`)**: nhận diện 9 cột chuẩn cùng các cột tùy chọn nghiệp vụ (`Chiết khấu`, `Chiết khấu %`, `Thuế VAT`, `Mã giao dịch`), đồng thời **cắt bỏ nghiêm ngặt** mọi cột PII (`Tên khách hàng`, `SĐT`, `Địa chỉ`, `Mã số thuế`) vào `dataset.dropped_columns`.
2. **Phân loại 3 tầng với 3 cờ tường minh (`use_for_revenue`, `use_for_sku`, `use_for_profit`) trên `2.470` dòng ứng viên:**
   - **Tầng 1 — Loại/Cách ly khỏi phân tích (`59` dòng, `included_in_clean = False`, `use_for_revenue = False`):**
     - Dòng thiếu ngày giao dịch, thiếu đơn giá/thành tiền, hoặc số lượng/thành tiền `≤ 0` (gắn chú thích nghi hàng tặng/0 đồng khi `quantity > 0` và `revenue == 0`).
     - Dòng không khớp phép nhân sau khi đã kiểm tra cả cột chiết khấu/VAT nếu có: phân biệt rõ nhãn `SAI_LECH_CAN_XAC_MINH_CHIET_KHAU` (`revenue < qty × price`) và `SAI_LECH_CAN_XAC_MINH_PHEP_NHAN`.
     - **Phân tách Trùng chắc chắn vs Nghi trùng:** Trùng `transaction_id` (`TRUNG_LAP_CHAC_CHAN`) luôn bị loại; dòng giống hệt toàn bộ trường nhưng không có mã giao dịch riêng (`NGHI_TRUNG_LAP`) mặc định **tạm cách ly chờ xác nhận** (`1` dòng trên bộ demo), cho phép kế toán bật duyệt giữ lại (`keep_suspected_duplicates=True`) trên thanh bên khi xác nhận đó là 2 dòng thật.
   - **Tầng 2 — Giữ một phần có gắn cờ cảnh báo (`63` dòng, `included_in_clean = True`, `use_for_revenue = True`):**
     - **59 dòng vừa thiếu Mã SKU vừa thiếu giá vốn** (`THIEU_MA_HANG; THIEU_GIA_VON`) → `use_for_revenue = True` (giữ trong tổng giá trị bán ghi nhận), `use_for_sku = False`, `use_for_profit = False`.
     - **2 dòng có mã SKU nhưng giá vốn bằng 0** (`GIA_VON_BANG_0`) → `use_for_sku = True`, nhưng `use_for_profit = False` (không đưa vào mẫu số biên lãi gộp để tránh phồng lãi giả tạo).
     - **2 dòng thiếu số hóa đơn** (`THIEU_SO_HOA_DON`) nhưng đủ mã SKU và giá vốn dương → vẫn đạt `use_for_profit = True`.
     - **Phép đối chiếu nhất quán:** $2.470 - 59 = \mathbf{2.411}$ dòng doanh thu (`use_for_revenue`); $2.411 - 59 = \mathbf{2.352}$ dòng SKU (`use_for_sku`); $2.352 - 2 = \mathbf{2.350}$ dòng lãi gộp (`use_for_profit`). Con số `8.715.979.882,31 đ` là **tổng giá trị giao dịch được hệ thống chấp nhận theo quy tắc kiểm toán hiện tại** (cần đối soát thêm với báo cáo kế toán nguồn khi áp dụng thực tế).
   - **Tầng 3 — Giao dịch sạch hoàn toàn (`2.348` dòng không cảnh báo + `63` dòng ngoại lệ mềm = `2.411` dòng trong `clean_df`):**
     - Hỗ trợ ghi đè danh sách tháng chưa đủ ngày (`incomplete_months_override`) bên cạnh gợi ý tự động ngưỡng ngày `< 25`.
3. **Định danh bất biến bằng mã băm `SHA-256`:**
   - Băm toàn bộ file đầu vào ra `data_sha256` (`6fd783de92...`), dùng làm khóa quản lý cache huấn luyện AI và ghi vào biên bản kiểm toán JSON.

---

### 3.3. Động cơ Thống kê, Phân tầng Hàng hóa & Bắt bệnh Dữ liệu — [analytics.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/analytics.py#L1-L368)
1. **Tổng hợp theo tháng (`build_monthly_summary`):**
   - Lọc tường minh qua `use_for_revenue`, `use_for_sku` và `use_for_profit` để tính doanh thu, lãi gộp phần đủ giá vốn, biên lãi gộp (`%`), số dòng giao dịch và số ngày mở bán cho từng tháng (`2026-01` → `2026-11`).
   - Đánh dấu tháng `2026-01` là tháng đỉnh doanh thu (`1.308.030.200 đ`) và tháng `2026-11` là kỳ chưa đủ ngày (`is_complete_period = False`, chốt đến `2026-11-10`, doanh thu `274.811.300 đ`).
2. **Phân tầng toàn bộ 963 mã SKU theo độ dày lịch sử bán (`build_sku_summary` — phân tầng mức độ sẵn sàng dữ liệu, không phải ABC tồn kho):**
   - **Tầng ≥ 6 tháng đủ (`tier_code = "A"`):** **31 mã** bán đều — chiếm **`16,93%` tổng doanh thu** và **`30,38%` tổng lãi gộp ghi nhận** — đủ độ dày chuỗi thời gian để đưa vào kiểm định ML và lập kế hoạch chia vốn.
   - **Tầng 2–5 tháng đủ (`tier_code = "B"`):** **270 mã** bán thưa — chỉ cung cấp bảng tra cứu lượng bán trung bình cơ sở, không ép AI dự báo.
   - **Tầng 1 tháng đủ (`tier_code = "C"`):** **653 mã** siêu thưa / đơn lẻ theo công trình — tách riêng để quan sát.
   - **Mới phát sinh kỳ chưa đủ (`tier_code = "T11_ONLY"`):** **9 mã** chỉ mới xuất hiện trong 10 ngày đầu tháng 11/2026.
   - Tính **Giá bán tham chiếu (`ref_price`)** và **Giá vốn tham chiếu (`ref_cost`)** bằng trung vị (`median`) trên toàn bộ dòng `use_for_profit == True`.
3. **Phát hiện 4 nhóm bất thường dữ liệu (`detect_anomalies`):**
   - **Giao dịch bán dưới giá vốn (`below_cost_df`):** Phát hiện **18 giao dịch** có `gross_profit < 0` (bán lỗ trực tiếp).
   - **Giao dịch biên lãi vượt ngưỡng 75% (`high_margin_df`):** Phát hiện **1 giao dịch** (`DXI60` với biên lãi `92,1%`) cần kiểm tra lại quy cách đơn vị tính.
   - **Dòng có mã hàng nhưng giá vốn bằng 0 (`zero_cost_df`):** **2 dòng**.
   - **Cặp mã trùng tên chỉ khác chữ hoa/thường (`case_collisions`):** Phát hiện **4 cặp mã** (`K027C`/`k027c`, `KB27W`/`kb27w`, `KG27W`/`kg27w`, `PTSI304150150NTP90`/`ptsi304150150ntp90`). Khi bật *"Gộp mã không phân biệt hoa/thường"*, tổng số SKU giảm từ **963** xuống **959** mã.

---

### 3.4. Động cơ Dự báo Lượng bán Dự kiến AI (Hướng 3) — [forecasting.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/forecasting.py#L25-L855)

```mermaid
sequenceDiagram
    participant P as Panel Vector hóa (_build_causal_monthly_panel)
    participant B as Walk-forward Nhân quả (T07 -> T10/2026)
    participant H as Holdout Độc lập (Chọn T07-T09 -> Chấm T10)
    participant R as 3 Kịch bản Lượng bán (_compute_risk_interval)

    P->>B: Gộp theo invoice_id, 17 đặc trưng dịch trễ < t + period_idx biết trước
    B->>B: Lọc SKU bằng _eligible_skus_before_period (< t), không nhìn tương lai
    B->>H: Chấm 21 SKU nhân quả tại T10 (Hybrid Auto-Fallback WAPE 40,07%)
    H->>R: Dự báo vận hành T11 (31 mã Nhóm A: 14 AI + 17 Cơ sở) -> Thấp <= Trung tâm <= Cao
```

1. **Kỹ thuật Đặc trưng Nhân quả, Đếm đúng Hóa đơn & Chống Selection Leakage (`_build_causal_monthly_panel`, `_aggregate_monthly_invoice_stats`, `_eligible_skus_before_period`):**
   - **Tổng hợp đúng cấp hóa đơn:** Các dòng cùng `invoice_id` trong cùng `(SKU, tháng)` được gộp lại thành đúng 1 hóa đơn để đếm đúng số hóa đơn duy nhất (`n_tx`) và quy mô đơn hàng lớn nhất (`max_tx_qty`); dòng thiếu mã hóa đơn giữ riêng thành sự kiện bán lẻ độc lập.
   - **18 đặc trưng (17 đặc trưng lịch sử dịch trễ `< t` + `period_idx` là chỉ số tháng biết trước):** gồm nhóm sức bán lịch sử (`lag_1..3`, `ma_3`, `med_3`, `exp_mean`, `exp_med`, `std_3`), nhịp hóa đơn (`tx_lag1`, `tx_ma3`, `tx_exp_mean`), dấu hiệu đơn công trình (`lumpiness_3`, `avg_order_size_3`, `cv_3`, `spike_ratio`), ngữ cảnh (`active_rate`, `price_log`, `period_idx`). Toàn bộ panel được vector hóa cho toàn danh mục SKU (không lọc trước theo tương lai).
   - **Loại bỏ hoàn toàn Selection / Survivorship Leakage:** Ở mỗi kỳ kiểm định `t`, danh sách SKU đủ chuẩn đánh giá được xác định thuần nhân quả bằng `_eligible_skus_before_period(panel, t, TIER_A_MIN_MONTHS)` (chỉ dựa trên các tháng `< t`): `T07` có `4` mã → `T08` `10` mã → `T09` `16` mã → `T10` **`21` mã** (tổng **`51` quan sát**; đã loại sạch 10 mã chỉ đạt mốc 6 tháng nhờ phát sinh bán ở T10).
2. **Bảng thi đấu 5 mô hình trên kiểm định cuốn chiếu nhân quả (`T07–T10`, `51` quan sát SKU ≥ 6 tháng trước từng kỳ):**
   - **Hạng 1:** `Trung bình tích lũy (Exp-Mean)` — MAE `29,49`, WAPE **`56,18%`**, RMSE `57,19`
   - **Hạng 2 (ML tốt nhất):** `RF-log1p (AI)` — MAE `32,62`, WAPE **`62,15%`**, RMSE `63,20` *(giảm `5,11` điểm % WAPE so với `MA-3 V1`)*
   - **Hạng 3 (Cơ sở Vòng 1):** `Trung bình 3 tháng` — MAE `35,31`, WAPE **`67,26%`**, RMSE `59,84`
   - **Hạng 4:** `RF-Residual (AI)` — MAE `36,73`, WAPE **`69,98%`**, RMSE `63,00`
   - **Hạng 5:** `GBDT-L1 (AI)` — MAE `38,82`, WAPE **`73,95%`**, RMSE `60,75`
3. **Kiểm định Độc lập Ngoài thời gian (`holdout_eval_summary`: Chọn trên `T07–T09` → Chấm mù trên `T10`):**
   - Chấm trên đúng **`21` mã SKU nhân quả** đã đạt `≥ 6` tháng hoạt động **trước** `2026-10` (`2` mã AI + `19` mã Cơ sở; lưu ý chỉ so sánh các mô hình trên cùng phạm vi 21 mã T10 này, không so chéo với bảng `T07–T10`):
     - **Hybrid Auto-Fallback:** WAPE **`40,07%`**, MAE **`15,72`**
     - **Trung bình 3 tháng (`MA-3`):** WAPE `55,54%`, MAE `21,79` *(Hybrid giảm `15,47` điểm % WAPE)*
     - **Trung bình tích lũy (`Exp-Mean`):** WAPE `55,77%`, MAE `21,88` *(Hybrid giảm `15,70` điểm % WAPE)*
     - **Thuần ML (`RF-log1p`):** WAPE `58,40%`, MAE `22,91` *(Hybrid giảm `18,33` điểm % WAPE)*
     - **Độ bao phủ thực nghiệm khoảng kịch bản `[Thấp, Cao]` trên `T10`:** **`52,4%`** (trên dữ liệu có đơn công trình nhảy vọt; vẫn phản ánh sai số kinh tế đáng kể cần quản trị bằng phân tích độ nhạy).
4. **3 Kịch bản Lượng bán Dự kiến Đơn điệu (`_compute_risk_interval`):**
   - Kết hợp phân vị sai số thực nghiệm với độ phân tán của 150 cây Random Forest để tạo 3 mốc `Thấp ≤ Trung tâm ≤ Cao`. Khi dự báo trung tâm bằng `0`, hệ thống vẫn giữ rủi ro chiều lên (`Cao > 0`) nếu lịch sử từng có đột biến bán dương thay vì khóa cứng `(0, 0, 0)`.
   - *Dự báo vận hành kỳ `2026-11`* (tại cuối `T10` có `31` mã Nhóm A hợp lệ): tự phân bổ **`14` mã dùng AI** (`RF-log1p`) và **`17` mã Fallback cơ sở**. *Lưu ý kinh tế:* Hóa đơn bán ra chỉ đo lượng đã bán, không ghi nhận phần cầu bị ẩn lúc hết hàng (*censored demand*).

---

### 3.5. Động cơ Tối ưu Hóa Nhập hàng & Chỉnh tay Có Kiểm soát — [optimizer.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/optimizer.py#L18-L505)

#### A. Mô hình toán học Quy hoạch Nguyên Tuyến tính 2 Pha (`solve_ortools_mip`) & Định giá Vốn Tồn kho FIFO
Với mỗi mã hàng $i \in \{1, \dots, N\}$ (được kiểm tra không trùng lặp mã SKU trong `validate_inputs`):
- Lượng bán dự kiến sau biến động: $D_i = \lceil D_{i,\text{base}} \times (1 + \Delta_{\text{demand}}) \rceil$; nhu cầu ròng cần nhập tối đa sau khi trừ tồn kho đầu kỳ $S_i$: $U_i = \max(0, D_i - S_i)$.
- Giá vốn nhập mới $c_i = c_{i,\text{ref}} \times (1 + \Delta_{\text{cost}})$, giá bán $p_i = p_{i,\text{ref}} \times (1 + \Delta_{\text{price}})$, lãi gộp đơn vị trên hàng nhập mới $\pi_i = p_i - c_i$.
- **Định giá vốn hàng tồn đầu kỳ theo FIFO:** Hàng tồn kho đầu kỳ $S_i$ xuất bán trước theo giá vốn lịch sử `opening_stock_cost` (mặc định bằng `ref_cost` trước sốc), phần bán thêm từ lượng mua mới mới tính theo giá nhập mới $c_i$ — tránh làm méo KPI lãi gộp mô phỏng khi chạy kịch bản sốc giá trên hàng đang có sẵn trong kho.

Bộ giải `Google OR-Tools` (`SCIP` / `CBC`, `RELATIVE_MIP_GAP = 0.0`, chia sẻ chung ngân sách thời gian tổng `time_limit_ms = 5000` cho cả 2 pha) tìm nghiệm nguyên $x_i \in \mathbb{Z}_{\ge 0}$:
1. **Chốt chặn biên lợi nhuận âm (Negative-Margin Guard):** Khóa $x_i = 0$ ngay khi $\pi_i \le 0$ và phát cảnh báo.
2. **Pha 1 — Tối đa hóa lãi gộp mô phỏng trên phần nhập mới ($Z^*$):**
   $$\max_{x} \sum_{i=1}^{N} \pi_i x_i \quad \text{s.t.} \quad \sum_{i=1}^{N} c_i x_i \le B, \quad 0 \le x_i \le U_i, \quad x_i \in \mathbb{Z}$$
3. **Pha 2 — Phá hòa (Tie-breaking) trong phần thời gian còn lại:** Nếu Pha 1 đạt `OPTIMAL`, tối đa hóa tổng số đơn vị nhập $\sum x_i$ sao cho $\sum \pi_i x_i \ge Z^* - 10^{-4}$ và $\sum c_i x_i \le B$.
4. **Chứng nhận nghiệm trung thực (`solver_status`, `stage1_status`, `stage2_status`, `repaired_post_solve`):** Chỉ gắn nhãn `OPTIMAL` khi cả Pha 1 và Pha 2 đều chứng minh tối ưu và bước hậu kiểm ràng buộc (`_verify_and_repair_budget`) không phải sửa bất kỳ số lượng nào; nếu bước hậu kiểm phải điều chỉnh do sai số số học, trạng thái tự hạ xuống **`REPAIRED_FEASIBLE`** (không giữ nhãn `OPTIMAL` sai sự thật).

> [!TIP]
> **Đối chiếu công bằng & Tách bạch 2 nguồn giá trị trên Top 8 SKU (`solver_status = OPTIMAL`, đã kiểm chứng thêm tính tối ưu độc lập bằng vét cạn Brute-Force trên bài toán nhỏ):**
> - **Tầng 1 — Hiệu quả tối ưu tổ hợp số nguyên (`OR-Tools MIP` vs `Safe Greedy` đã cùng chặn lỗ):** Ở kịch bản ngân sách **75 triệu đồng**, `Safe Greedy` để dư `3.524.093 đ` (lãi gộp mô phỏng `20.111.787 đ`). `OR-Tools MIP` tìm ra tổ hợp bớt 3 vòi xịt `CFV102A` để mua thêm 1 bồn cầu `AC989VNBW1`, giảm tiền nhàn rỗi xuống **`40.692 đ`** và nâng lãi gộp mô phỏng lên **`20.241.308 đ`** (cao hơn **`+129.521 đ` / `+0,64%`** trên cùng ràng buộc).
> - **Tầng 2 — Hiệu quả quy tắc chặn biên lãi âm:** Ở kịch bản sốc giá **90 triệu đồng** (vốn +5%, bán -5%, cầu +20%), bồn cầu `AC989VNBW1` chuyển sang lỗ `-127.678 đ/bộ`; quy tắc chặn lỗ khóa `buy_qty = 0`, tránh được khoảng **`1.021.422 đ`** lãi gộp âm so với `Greedy V1`.
> - *Giới hạn giả định kinh tế:* Mô hình là bài toán đơn kỳ tĩnh — chưa bao gồm chi phí lưu kho (*holding cost*), MOQ, quy cách đóng thùng, thời gian giao hàng (*lead time*) hay chi phí tồn đọng cuối kỳ.

#### B. Quản trị Phê duyệt 3 Tầng & Chỉnh tay Có Kiểm soát (`Soft Override`)
- **Phân tách `valid` vs `constraints_satisfied`:** `evaluate_manual_plan` cho phép chủ cửa hàng chỉnh cột `Chốt nhập` và tính toán trung thực ($\text{sold}_i = \min(D_i, S_i + x_i)$, không thổi phồng doanh thu), đồng thời đánh dấu `constraints_satisfied = False` (`status_label = "CÓ CẢNH BÁO RÀNG BUỘC"`) nếu vượt ngân sách, mua mã lỗ hoặc nhập vượt nhu cầu.
- **Đóng dấu quản trị 3 tầng (`compute_approval_stamp` trong [simulator.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/simulator.py#L125-L150)):** Tất cả 3 cờ xác nhận (`inventory_confirmed`, `purchase_terms_confirmed`, `approved_by_user`) đều mặc định **`False`**. Kiểm tra chặt `valid`, `budget_compliant`, mã lãi âm, `over_order_qty > 0`, `solver_status` (`FALLBACK/INVALID`) và chỉ cấp dấu **`ĐÃ PHÊ DUYỆT`** khi người dùng xác nhận đủ cả 3 bước trên giao diện.

---

### 3.6. Động cơ Mô phỏng Kịch bản & Xuất Kiểm toán — [simulator.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/simulator.py#L21-L295)
- **`compare_scenarios`:** Chạy đồng thời Kịch bản A và Kịch bản B trên cùng bộ giải (`MIP`, `Safe Greedy`, hoặc `Greedy V1`), tạo bảng đối chiếu 10 chỉ tiêu tài chính (`kpi_comparison_df`) và bảng chênh lệch số lượng nhập từng mã SKU (`sku_comparison_df`).
- **`export_order_excel_bytes` & `export_order_csv_bytes`:** Xuất file kèm dấu phê duyệt 3 tầng, trạng thái Pha 1 / Pha 2, cờ hậu kiểm và chú thích phương pháp giá vốn FIFO.
- **`build_audit_payload` & `save_audit_snapshot`:** Lưu trọn bộ mã băm `data_sha256`, tham số kịch bản, `solver_meta` (`stage1_status`, `stage2_status`, `repaired_post_solve`, `constraints_satisfied`), trạng thái phê duyệt và kế hoạch từng mã vào `retailpilot_ai/audit_logs/`.

---

### 3.7. Động cơ Cố vấn Chiến lược Hybrid LLM (Tùy chọn & Bảo mật) — [copilot.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/src/copilot.py#L31-L860)
1. **Vai trò chuẩn hóa:** Kết quả tài chính và phương án nhập hàng luôn do **Python + ML + OR-Tools MIP** tính và kiểm chứng; LLM là thành phần **diễn giải tùy chọn**, không được tự tính lại, không thay đổi trạng thái phê duyệt và tự động chuyển về bản phân tích định lượng cục bộ khi chưa cấu hình hoặc lỗi API.
2. **Bộ trích xuất tham số tiếng Việt (`extract_scenario_from_prompt`):**
   - Tách 3 luồng độc lập (`whatif_simulation`, `data_audit`, `forecast_explain`) — các câu hỏi kiểm toán và giải thích dự báo **không gọi thừa bộ giải MIP** và xử lý an toàn khi `eval_months` rỗng.
   - Bóc tách chính xác ngân sách (`55 triệu`, `1,2 tỷ`, phân số tương đối như `"giảm một phần tư vốn"`), biến động `%` và `"phần trăm"` bằng chữ, xử lý đúng chiều giảm của cụm `"hạ giá 4%"` (`-4%`), gắn cờ `needs_confirmation` nếu có tham số chưa rõ, và dựng riêng mốc cơ sở `baseline_mip` trên kịch bản `Trung tâm` (`expected`).
3. **Bảo mật kết nối & dữ liệu (`LLMConfig`, `call_llm_api`, `build_llm_context_payload`):**
   - **Phân loại Local Endpoint chặt chẽ (`urlparse` + `ipaddress.is_loopback`):** Chặn triệt để lỗ hổng giả mạo chuỗi con kiểu `https://notlocalhost.example.com/v1` và chặn giao thức ngoài `http`/`https`.
   - **Bảo vệ Gemini API Key:** Truyền khóa qua HTTP header `x-goog-api-key` (không đưa `?key=` lên URL) và lọc bỏ mọi bí mật/query string khỏi thông báo lỗi (`_sanitize_url_for_log`, `_redact_secrets`).
   - **Che giá vốn, cách ly Prompt Injection & Xác nhận người dùng:** Mặc định bật `mask_cost_for_cloud_llm = True` (ẩn `adj_cost`, `purchase_cost`, `gross_profit` VND; ẩn SĐT/email/số tiền trong câu hỏi người dùng), bọc dữ liệu không tin cậy trong `<untrusted_business_data>`, thoát ký tự HTML trên UI (`html.escape`), và yêu cầu người dùng tích đồng ý (`cloud_consent_granted`) trước khi gửi bản tóm tắt ra Cloud API bên ngoài.

---

## 4. Chi tiết Thiết kế Giao diện & Thành phần trên Từng Màn hình ([app.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/app.py))

### 4.1. Hệ thống Thiết kế "Sổ cái Sứ Ấm" (Warm Porcelain Light)
- **Bảng màu (Color Tokens):**
  - Nền trang chính (`--rp-bg`): `#F7F5F0` (Sứ ấm dịu mắt).
  - Bề mặt thẻ (`--rp-surface`): `#FFFFFF` với viền mảnh `1px solid rgba(28, 25, 23, 0.08)` và góc bo `12px`.
  - Thanh bên (`Sidebar`): `#F0ECE4` (Màu ngà sổ cái).
  - Hệ chữ 3 cấp độ: `#1C1917` (Mực chính), `#57534E` (Mực phụ), `#78716C` (Ghi chú mờ).
  - Màu nhấn duy nhất (`--rp-accent`): `#0F5C5C` (Xanh gốm sứ đậm — Deep Ceramic Teal), kết hợp màu hổ phách `#D97706` cho cảnh báo dữ liệu/khoảng rủi ro và đỏ `#B91C1C` cho cảnh báo chặn lỗ/vượt vốn.
- **Kiểu chữ (Typography):**
  - `IBM Plex Sans` (`400/500/600`) cho toàn bộ tiêu đề và nội dung tiếng Việt.
  - `IBM Plex Mono` (`font-variant-numeric: tabular-nums`) cho toàn bộ con số tiền tệ, phần trăm, mã SKU, badge trạng thái và trục biểu đồ để các chữ số luôn thẳng cột tuyệt đối.
- **Thành phần UI đặc trưng (Signature Components):**
  - `status_badge(label, tone)`: Viên thuốc trạng thái mono gọn kèm chấm tròn hình học (`● AI`, `● Cơ sở`, `● Kỳ chưa đủ`, `● Chặn lỗ`, `● Trong hạn mức`).
  - `render_budget_meter(...)`: Thanh đo tiến độ giải ngân ngân sách tùy chỉnh bằng HTML/CSS, hiển thị hạn mức ngân sách, số tiền đã phân bổ (`%`), số tiền còn dư/vượt mức và dòng ghi chú hiệu quả OR-Tools.
  - `html_block(markup)`: Hàm chuẩn hóa HTML đa dòng loại bỏ khoảng trắng đầu dòng để trình duyệt Markdown của Streamlit không bao giờ hiểu nhầm thẻ HTML thành khối mã `<pre><code>`.

---

### 4.2. Trạng thái Khởi động Trắng (Blank Onboarding Screen — Khi chưa nạp file)
Khi doanh nghiệp mới mở ứng dụng (`rp_uploaded_file is None`), hệ thống **không nạp sẵn bất kỳ dữ liệu mẫu nào**:
- **Trên Sidebar (Cột trái):**
  - Logo SVG phẳng + thương hiệu `RetailPilot AI` (`Chạy cục bộ · Bảo mật giá vốn`).
  - Mục `Dữ liệu bán hàng`: Badge `● Chưa nạp dữ liệu`, 2 nút tải `File mẫu .xlsx` và `File mẫu .csv`.
  - Ghi chú cam kết: *"AI không lưu bộ nhớ cũ. Hệ thống chỉ huấn luyện trực tiếp trên file lịch sử bán hàng bạn tải lên."*
- **Trên Vùng Chính (Main Canvas):**
  - Tiêu đề trang: `Bắt đầu phân tích bán hàng` · `Chưa nạp dữ liệu`.
  - **Thẻ 1 — `Nạp file lịch sử bán hàng của doanh nghiệp`** (kèm badge `● 1 file chuẩn · 9 cột`): Ô kéo-thả file `.xlsx` / `.csv` (`st.file_uploader`). Ngay khi thả file hợp lệ vào, hệ thống tự động làm sạch, huấn luyện mới 100% mô hình dự báo từ con số 0 và mở ra 5 màn hình làm việc.
  - **Thẻ 2 — `Cấu trúc 9 cột đầu vào chuẩn`** (kèm badge `● Tự động loại bỏ cột PII`): Hiển thị 9 chip đánh số `01` đến `09` tương ứng với 9 cột chuẩn và 2 nút tải file mẫu `.xlsx` / `.csv`.

---

### 4.3. Thanh Bên (Sidebar — Khi đã nạp file lịch sử bán hàng)
Sau khi doanh nghiệp nạp file, Sidebar hiển thị 4 cụm điều khiển xuyên suốt cả 5 màn hình:
1. **Dữ liệu bán hàng:**
   - Badge xanh `● Đã nạp: <tên file>`.
   - Nút **`Xóa cache & Huấn luyện lại`**: Xóa toàn bộ bộ nhớ đệm `@st.cache_data` trong RAM, ép hệ thống đọc lại file và huấn luyện lại toàn bộ mô hình ML từ đầu kèm thông báo thời gian huấn luyện mới.
   - Nút **`Đổi file / Xóa dữ liệu`**: Xóa dữ liệu đang mở và đưa ứng dụng về trạng thái khởi động trắng ban đầu.
2. **Chuẩn hóa & Kiểm toán:**
   - Checkbox `Gộp mã không phân biệt hoa/thường` (mặc định tắt = 963 SKU; bật = gộp 4 cặp mã trùng thành 959 SKU và tự động huấn luyện lại).
   - Mục mở rộng **`Tùy chọn kiểm toán nâng cao`**: chọn định dạng số/tiền tệ (`Tự động`, `Việt Nam 1.000.000,5`, `Quốc tế 1,000,000.5`) và công tắc duyệt giữ dòng nghi trùng sau khi kế toán xác minh (`keep_suspected_duplicates`).
3. **Phạm vi lập kế hoạch (áp dụng cho Màn hình 3, 4, 5):**
   - Radio 3 lựa chọn:
     - `Top 8 mã bán chạy chủ lực`
     - `Nhóm bán đều ≥ 8 tháng (13 mã)`
     - `Toàn bộ Nhóm A ≥ 6 tháng (31 mã)`
4. **Chân trang truy vết (Metadata Footer):**
   - Hiển thị `Mã dữ liệu` (10 ký tự đầu của `SHA-256`), `Kỳ dữ liệu` (`2026-01-05 → 2026-11-10`), và thời điểm `Huấn luyện: HH:MM:SS (X,Xs)`.

---

### 4.4. Thanh Điều hướng 5 Bước & Chi tiết 5 Màn hình Nghiệp vụ

Ở đầu vùng chính là thanh điều hướng `st.segmented_control` gồm **5 bước làm việc**:

#### 🖥️ Màn hình 1: `"1. Dữ liệu & Tổng quan"` ([app.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/app.py#L988-L1208))
- **Tiêu đề trang:** `Tổng quan kinh doanh` kèm nhãn kỳ `T01–T11/2026` và tổng số dòng hợp lệ / số SKU ở góc phải.
- **Dải thông báo bảo mật (nếu file tải lên có cột thừa/PII):** Báo rõ đã tự động cắt bỏ các cột ngoài danh mục chuẩn theo Luật 91/2025/QH15.
- **Hàng 4 thẻ KPI tổng quan:**
  1. `Giá trị bán ghi nhận`: **`8,72 tỷ đ`** (`8.715.979.882 đ · 248 ngày giao dịch`).
  2. `Lãi gộp đủ giá vốn`: **`906,87 tr đ`** (`Biên gộp 10,69% · 2.350 dòng`).
  3. `Giao dịch hợp lệ`: **`2.411 / 2.470`** (`963 mã hàng · 2.352 dòng đủ mã`).
  4. `Ngoại lệ cần xác minh`: **`122 dòng`** (`63 giữ một phần · 59 loại khỏi phân tích`).
- **Thẻ Biểu đồ chính (`Doanh thu và biên lãi gộp theo tháng`):**
  - Biểu đồ kết hợp Cột & Đường (Plotly Dual-Axis): cột xám ấm `#D6D1C7` cho các tháng thường, cột **xanh đậm `#0F5C5C`** nhấn tháng doanh thu cao nhất (`2026-01`: `1.308` triệu đ), cột **hổ phách `#D97706`** đánh dấu kỳ chưa đủ ngày (`2026-11`: `275 *` triệu đ), và đường gấp khúc đen `#1C1917` biểu diễn `Biên lãi gộp (%)` (đạt đỉnh `18,61%` vào tháng 07/2026). Nhãn số được neo gọn ở chân cột để không bao giờ đè lên đường biên lãi.
- **Khu vực chia đôi bất đối xứng `[0.95, 1.45]` phía dưới:**
  - **Cột trái — Thẻ `Cảnh báo chất lượng dữ liệu`:**
    - Liệt kê 4 chỉ báo rủi ro: `18 giao dịch bán dưới giá vốn`, `1 giao dịch biên lãi vượt 75%`, `2 dòng có mã hàng nhưng giá vốn bằng 0`, và `4 cặp mã chỉ khác chữ hoa/thường`.
    - 2 mục mở rộng (`st.expander`): *Chi tiết giao dịch lãi âm và biên cao* (bảng chi tiết từng dòng hóa đơn bán lỗ) và *Bảng kiểm soát đối chiếu tổng thể*.
  - **Cột phải — Thẻ `Bảng ngoại lệ truy vết` (`122 dòng`):**
    - Bộ lọc radio 3 chế độ (`Tất cả`, `Loại khỏi phân tích`, `Giữ một phần doanh thu`) và bảng dữ liệu chi tiết tới từng file nguồn, dòng nguồn, ngày, mã SKU, lý do ngoại lệ và cách xử lý.

---

#### 🖥️ Màn hình 2: `"2. Dự báo Nhu cầu AI"` ([app.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/app.py#L1290-L1630))
- **Tiêu đề trang:** `Dự báo lượng bán dự kiến` · `Tháng 11/2026`.
- **Hàng 4 thẻ Phân tầng theo độ dày lịch sử bán:**
  1. `Tầng ≥ 6 tháng đủ` (**`31 mã`**, `16,9% DT · 30,4% lãi gộp`, badge `● Đủ lịch sử ML`).
  2. `Tầng 2–5 tháng đủ` (**`270 mã`**, badge `● Cơ sở`): Chỉ tra cứu trung bình cơ sở, không ép AI đoán.
  3. `Tầng 1 tháng đủ` (**`653 mã`**, badge `● Quan sát`): Tách riêng để không đoán bừa.
  4. `Mới phát sinh kỳ chưa đủ` (**`9 mã`**, badge `● Kỳ chưa đủ`): Tổng 963 SKU toàn danh mục.
- **Dải thông báo kết quả kiểm định cuốn chiếu nhân quả (Walk-forward):** Hiển thị mô hình AI dẫn đầu (`RF-log1p (AI)`), số quan sát nhân quả `51` (`T07–T10`), tỷ lệ phân bổ kỳ tới (`14` mã AI, `17` mã Fallback cơ sở) và ghi chú hóa đơn không ghi nhận cầu ẩn khi hết hàng.
- **Hàng 2 thẻ song song `[1.3, 1.0]`:**
  - **Cột trái — `Bảng thi đấu kiểm định theo thời gian` (badge `● Walk-forward`):** Bảng xếp hạng 5 phương pháp theo `MAE`, `WAPE (%)` và `RMSE`, kèm dòng kiểm định độc lập chống selection leakage (`T07–T09 → T10`, `21` SKU nhân quả: Hybrid `40,07%` vs `MA-3` `55,54%`, `Exp-Mean` `55,77%`, `RF-log1p` `58,40%`, độ bao phủ thực nghiệm `[Thấp, Cao]` `52,4%`).
  - **Cột phải — `Yếu tố ảnh hưởng mạnh nhất`:** Biểu đồ cột ngang 7 đặc trưng có mức đóng góp (`Feature Importance %`) lớn nhất trong mô hình `RF-log1p (AI)`.
- **Thẻ `Lượng bán dự kiến trọn tháng 11/2026 — 3 kịch bản nhu cầu`:** Bảng 31 mã Nhóm A với `KB Thấp`, `KB Trung tâm`, `KB Cao`, `Nguồn chọn`, `WAPE AI`, `WAPE Cơ sở` và tham chiếu 10 ngày đầu T11.
- **Thẻ `Soi chi tiết và giải thích theo từng mã hàng` (SKU Deep-Dive)** và 2 mục tra cứu mở rộng Nhóm B / Nhóm C.

---

#### 🖥️ Màn hình 3: `"3. Kế hoạch Nhập hàng"` ([app.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/app.py#L1640-L2050))
- **Thẻ Cấu hình đầu vào:** `Ngân sách nhập hàng (VND)`, `Nguồn lượng bán dự kiến` (`Dự báo AI` vs `Trung bình 3 tháng`), `Kịch bản lượng bán` (`Thấp / Trung tâm / Cao`), và `Chế độ thời điểm lập kế hoạch` (`Đầu kỳ trọn tháng` vs `Bổ sung giữa kỳ` trừ lượng đã bán 10 ngày đầu tháng).
- **Trạng thái tồn kho tường minh (`unknown` / `assumed_zero` / `confirmed`):** Khai báo trực tiếp hoặc upload file tồn kho; không tự mặc định đơn chưa nhập tồn kho là đơn đã phê duyệt.
- **Thẻ `Bảng duyệt kế hoạch nhập hàng` (badge `OR-Tools · OPTIMAL/FEASIBLE`):** Bảng `st.data_editor` hiển thị cả cột **`Safe Greedy`** lẫn **`Gợi ý MIP`** và cho phép chủ tiệm chỉnh trực tiếp cột **`Chốt nhập`**.
- **Khung Xác nhận & Phê duyệt 3 tầng:** 2 checkbox tường minh (*Đã xác nhận giá nhập, MOQ & điều kiện nhà cung cấp* và *Phê duyệt phát hành đơn đề xuất nhập hàng này*, đều mặc định `False`) gắn dấu tự động `BẢN MÔ PHỎNG → BẢN ĐỀ XUẤT → ĐÃ PHÊ DUYỆT` vào file Excel, CSV và Audit JSON.
- **Thanh `Phân bổ ngân sách nhập hàng`**, **4 thẻ KPI**, và **4 nút xuất hồ sơ** (`Xuất Excel`, `Xuất CSV`, `Tải kiểm toán .json`, `Lưu vào máy`).

---

#### 🖥️ Màn hình 4: `"4. Mô phỏng Kịch bản"` ([app.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/app.py#L2055-L2375))
- **Thẻ `Kịch bản mô phỏng nhanh`:** 3 nút 1-click (`90tr → 45tr sốc giá`, `75tr → 50tr`, `90tr sốc giá cứu lỗ`), chọn nguồn lượng bán dự kiến và **3 bộ giải đối chiếu** (`OR-Tools MIP`, `Safe Greedy có chặn lỗ`, `Greedy Vòng 1`).
- **2 Thẻ Cấu hình song song (`Kịch bản A` vs `Kịch bản B`)**, **dải đối chiếu tách bạch `OR-Tools MIP` vs `Safe Greedy` vs `Greedy V1`**, **2 thanh phân bổ vốn**, **bảng 10 chỉ tiêu + biểu đồ cột nhóm**, và xuất biên bản kiểm toán JSON.

---

#### 🖥️ Màn hình 5: `"5. Cố vấn AI Copilot"` ([app.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/app.py#L2380-L2735))
- **Mục cấu hình LLM (`OpenAI-Compatible` & `Google Gemini`):** Kiểm tra nghiêm ngặt `Localhost` bằng `urlparse/ipaddress`, bật mặc định `Ẩn đơn giá vốn & giá trị tuyệt đối (VND)`, yêu cầu **tích đồng ý chia sẻ dữ liệu tối giản ra Cloud API**, truyền Gemini API key qua header `x-goog-api-key`.
- **Thẻ `Nhận định chiến lược & Khuyến nghị hành động` (Executive Brief)** và **Thẻ `Hỏi–Đáp & Điều khiển Mô phỏng OR-Tools bằng Tiếng Việt`**: Hiển thị rõ dải tham số đã trích xuất (gắn cảnh báo `Cần xác nhận tham số` nếu có cụm chưa rõ), chỉ kích hoạt solver cho câu hỏi `what-if`, đối chiếu trực tiếp `OR-Tools MIP` vs `Safe Greedy` ngay trong luồng chat.

---

## 5. Bộ Kiểm thử Tự động (`tests/`) & Kết quả Xác minh

Hệ thống được bảo vệ bởi **42 bài kiểm thử tự động (`pytest -v tests`, kết quả thực thi `42 passed` trong `81,90s`)** chia làm **7 tệp**:

| Tệp kiểm thử | Số bài test | Nội dung kiểm chứng cốt lõi |
| :--- | :---: | :--- |
| [test_app_smoke.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/tests/test_app_smoke.py) | 2 | Kiểm tra ứng dụng khởi động trắng không nạp sẵn dữ liệu mẫu và kiểm tra trọn luồng nạp file → duyệt qua cả 5 màn hình → bấm câu hỏi Copilot Màn hình 5 → bấm huấn luyện lại → xóa dữ liệu về trắng không lỗi. |
| [test_cleaner.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/tests/test_cleaner.py) | 11 | Đối soát khớp 100% Vòng 1 (`2.411` dòng / `8.715.979.882,31 đ` / `122` ngoại lệ), cắt bỏ PII (`Tên KH`, `SĐT`, `Mã số thuế`), parser tiền tệ VN/US (`"1,5"`, `"1.000.000"`, số mơ hồ), cờ tường minh `use_for_revenue`, cột chiết khấu/VAT, cách ly & duyệt nghi trùng vs trùng `transaction_id`, và `incomplete_months_override`. |
| [test_forecasting.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/tests/test_forecasting.py) | 2 | Kiểm tra tính tất định (`seed=42`), tính đơn điệu `Thấp <= Trung tâm <= Cao`, kiểm định độc lập `T07–T09 → T10` và tự hạ cấp an toàn khi `< 6` tháng. |
| [test_forecasting_leakage.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/tests/test_forecasting_leakage.py) | 4 | Chống Selection/Survivorship Leakage (`SKU_B` bán ở T10 không được lọt vào T10; xác minh đúng `21` SKU Holdout T10 và `51` quan sát Walk-forward trên dữ liệu thật), đếm đúng hóa đơn duy nhất (`invoice_id`), và giữ rủi ro chiều lên khi dự báo bằng `0`. |
| [test_optimizer.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/tests/test_optimizer.py) | 12 | Đối soát 100% Sheet 06 Vòng 1, đối chiếu công bằng `OR-Tools MIP` vs `Safe Greedy` (`+129.521 đ` mốc 75tr), **kiểm chứng vét cạn Brute-Force** chứng minh tối ưu toàn cục trên bài toán nhỏ, định giá vốn tồn đầu kỳ theo **FIFO**, chặn trùng SKU, hạ cấp `REPAIRED_FEASIBLE` khi hậu kiểm chỉnh nghiệm, và kiểm chứng đóng dấu phê duyệt 3 tầng. |
| [test_simulator.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/tests/test_simulator.py) | 1 | Kiểm tra đối chiếu song song Kịch bản A vs B, xuất file Excel/CSV và lưu/đọc biên bản kiểm toán JSON. |
| [test_copilot.py](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/tests/test_copilot.py) | 10 | Kiểm tra parser tiếng Việt (`"Hạ giá 4%" → -4%`, `"phần trăm"`, phân số vốn), chặn giả mạo `notlocalhost.example.com`, truyền khóa Gemini qua `x-goog-api-key` + lọc bí mật khỏi lỗi, tách luồng không gọi thừa MIP, xử lý `eval_months` rỗng, dùng đúng mốc `expected` cho baseline, ẩn giá vốn và cách ly prompt injection. |

---

## 6. Hướng dẫn Vận hành & Cắm Nóng Bộ não LLM

1. **Khởi chạy ứng dụng:**
   ```powershell
   cd "retailpilot_ai"
   streamlit run app.py --server.port 8501
   ```
2. **Nạp dữ liệu bán hàng:**
   - Mở `http://localhost:8501`, kéo thả file [customer_sales_input_demo.xlsx](file:///C:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/data/customer_sales_input_demo.xlsx) (hoặc bất kỳ file lịch sử bán hàng 9 cột nào của doanh nghiệp) vào ô tải file trung tâm.
3. **Cắm `Link API` & `API Key` cho Bộ não LLM (Màn hình 5):**
   - Chuyển sang tab **`5. Cố vấn AI Copilot`**, mở mục **`Cấu hình kết nối Bộ não LLM (Link API / API Key / Model)`**:
     - **Nếu dùng Google Gemini Free (Google AI Studio):** Chọn `Google Gemini API`, giữ nguyên Base URL `https://generativelanguage.googleapis.com/v1beta`, Model `gemini-2.5-flash`, dán `API Key` và bấm **`Lưu cấu hình LLM`**.
     - **Nếu dùng Groq / OpenRouter / OpenAI:** Chọn `Chuẩn OpenAI-Compatible`, điền Base URL (ví dụ `https://api.groq.com/openai/v1` hoặc `https://openrouter.ai/api/v1`), điền tên model và `API Key`.
     - **Nếu tự host Local LLM (Ollama):** Chọn `Chuẩn OpenAI-Compatible`, bật tích *Cho phép gọi Localhost không cần API Key*, điền Base URL `http://localhost:11434/v1` và tên model (ví dụ `qwen2.5:7b`).
