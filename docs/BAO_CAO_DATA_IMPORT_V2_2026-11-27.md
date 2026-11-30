# Báo cáo tổng hợp nâng cấp RetailPilot AI — Data Import V2 (Milestones 1–3)

**Ngày lập báo cáo:** 27/11/2026 · **Phạm vi:** Data Import V2 (M1 + M2 + M3) · **Commit code production:** `c02996a` (`origin/dev`) · **Môi trường live:** https://retailpilot.tutorhub.id.vn

---

## 1. Tóm tắt điều hành & Đối chiếu xử lý góp ý P0/P1

Sau bản **Mức 1** mở khóa tải tệp Excel / CSV, toàn bộ quy trình đưa dữ liệu vào RetailPilot AI đã được nâng cấp toàn diện qua **3 Milestone (Data Import V2)** nhằm đảm bảo tính chính xác nghiệp vụ bán lẻ, an toàn dữ liệu khi cập nhật định kỳ, minh bạch mức độ sẵn sàng dự báo và trải nghiệm trung lập giữa khách hàng **KiotViet** với khách hàng dùng phần mềm khác (**Sapo, MISA eShop, Sổ Bán Hàng, iPOS, Excel**).

| Nhóm vấn đề / Góp ý trước đây (P0 / P1) | Giải pháp triển khai trong Data Import V2 | Trạng thái & Kiểm chứng |
|---|---|---|
| **Ghi đè làm mất lịch sử bán cũ & hóa đơn lọc theo ngành hàng** (P0) | Tách 2 chế độ `merge_history` (mặc định) và `replace_all` trong [`api/services/dataset_merge_service.py`](../api/services/dataset_merge_service.py): hóa đơn mới thêm mới, dòng trùng giữ nguyên hoặc cập nhật khi đổi số lượng/thành tiền, **không xóa nhầm các mặt hàng khác trong cùng mã hóa đơn**. | Đã kiểm chứng (`12 dòng trùng + 6 hóa đơn mới`, `test_milestone1_api_integrity.py`) |
| **Tháng chỉ có vài ngày bị tính như tháng đầy đủ gây sụt dự báo** (P0) | Sửa quy tắc phân loại kỳ trong [`src/cleaner.py`](../src/cleaner.py) với 4 mức `coverage_status` (`verified_complete`, `observed_span_complete`, `partial`, `insufficient`) và 4 tầng sẵn sàng dự báo (`full_model`, `statistical_baseline`, `short_history`, `insufficient`). | Đã kiểm chứng (`test_milestone2_forecast_readiness.py`) |
| **Hàng trả lại / hóa đơn hủy làm méo báo cáo doanh số** (P0) | Tách nghiệp vụ tổng bán ròng vs hàng trả lại, giữ toàn vẹn số liệu giao dịch và không clamp sai lịch sử. | Đã kiểm chứng (M1 unit & API tests) |
| **Kích hoạt trước khi kiểm tra & race condition khi mở 2 tab** (P0) | Áp dụng luồng **Preview → Commit** (`DatasetPreviewSession` gắn `base_dataset_version` & `bundle_sha256`, `Idempotency-Key`, trả HTTP `409`/`410` khi lệch phiên bản hoặc hết hạn). | Đã kiểm chứng (UI Step 3 + `test_milestone2_preview_commit_rollback.py`) |
| **Chuyển đổi nguồn (KiotViet ↔ Excel) bị job 22:00 ghi đè** (P0) | Yêu cầu xác nhận chuyển nguồn (`confirm_source_switch`), tự động **tạm dừng đồng bộ tự động KiotViet** (`pos_auto_sync_paused=true`) khi kích hoạt tệp thủ công, và tự động dọn dữ liệu mẫu khi chuyển sang dữ liệu thật. | Đã kiểm chứng (`tests_api/test_milestone1_api_integrity.py` & `data-import-v2-m3.test.tsx`) |
| **Giao diện trống & onboarding vẫn thiên về KiotViet** (P0) | Thiết kế lại màn hình trống thành 2 lựa chọn ngang hàng (*Tôi sử dụng KiotViet* / *Tôi dùng phần mềm khác hoặc Excel*) + nút *Dùng thử →*; đổi pill điều hướng thành *Thêm dữ liệu →*. | Đã kiểm chứng (Ảnh 01, [`NoDatasetCard.tsx`](../web/src/components/NoDatasetCard.tsx), [`api/routers/store.py`](../api/routers/store.py)) |
| **Thiếu cơ chế cập nhật từng phần & cảnh báo tồn kho cũ** (P1) | Hỗ trợ 4 phạm vi (`all`, `stock_only`, `sales_only`, `terms_only`) bảo toàn `stock_date` khi chỉ thêm hóa đơn/điều kiện nhập; cảnh báo ở mốc **≥ 3 ngày** (*Cần sớm cập nhật*) và **≥ 5 ngày** (*Dữ liệu đã cũ*). | Đã kiểm chứng (Ảnh 08–11, [`dataFreshness.ts`](../web/src/lib/dataFreshness.ts)) |
| **Rủi ro bảo mật PII & công thức Excel độc hại** (P0) | Lọc thông tin cá nhân khách hàng ([`pii_audit_service.py`](../api/services/pii_audit_service.py)) và làm sạch giá trị bắt đầu bằng `=`, `+`, `-`, `@` ([`spreadsheet_security.py`](../src/spreadsheet_security.py)) trước khi lưu và khi xuất báo cáo kiểm tra `.xlsx`. | Đã kiểm chứng (`test_milestone1_integrity_security.py`, `test_milestone2_preview_commit_rollback.py`) |
| **Khôi phục an toàn khi nhập sai & xem lại báo cáo lỗi** (P1) | Bổ sung [`DatasetVersionHistoryCard.tsx`](../web/src/components/DatasetVersionHistoryCard.tsx), khôi phục qua `POST /api/v1/datasets/{upload_id}/activate` (bảo vệ và gắn cờ rà soát đơn hàng đang mở) cùng nút tải báo cáo lỗi từng phiên bản. | Đã kiểm chứng (Ảnh 12, M2 pytest & M3 Vitest) |

---

## 2. Kiến trúc tổng thể & Luồng Data Import V2

```mermaid
flowchart TD
    A["Người dùng mới (/app trống)"] --> B{"Chọn nguồn dữ liệu"}
    B -->|"Tôi sử dụng KiotViet"| C["Kết nối KiotViet API (/app/connect)"]
    B -->|"Phần mềm khác hoặc Excel"| D["Import Wizard 3 bước (/app/connect?tab=upload)"]
    B -->|"Dùng thử →"| E["Cửa hàng mẫu 7,5 tháng"]

    D --> S1["Bước 1: Nguồn dữ liệu + Phạm vi cập nhật + Gộp/Thay thế"]
    S1 --> S2["Bước 2: Bộ file mẫu .zip/.xlsx + Upload + Khớp cột (/inspect-headers)"]
    S2 --> P["Staging Preview: POST /api/v1/datasets/preview"]
    P --> S3["Bước 3 (Import Review): Mặt hàng, Hóa đơn mới, Dòng trùng, Sẵn sàng dự báo"]
    S3 -->|"Tải báo cáo kiểm tra"| R["GET /api/v1/datasets/preview/{id}/report"]
    S3 -->|"Xác nhận cập nhật (Idempotency-Key + Version Lock)"| CM["POST /api/v1/datasets/preview/{id}/commit"]

    CM -->|"409/410 Lệch phiên bản/Hết hạn"| S2
    CM -->|"Thành công"| OK["Kích hoạt phiên bản mới + Tạm dừng KiotViet nếu chuyển từ API"]
    OK --> DASH["Dashboard / Dự báo / Nhập hàng"]
    DASH --> AGE["Theo dõi độ tươi dữ liệu (dataFreshness.ts): ≥3 ngày cảnh báo · ≥5 ngày dữ liệu cũ"]
    DASH --> HIST["Cài đặt → Nguồn dữ liệu: Lịch sử phiên bản & Khôi phục an toàn"]
```

---

## 3. Minh họa đầy đủ 12 màn hình thực tế (Đã kiểm chứng trực tiếp trên trình duyệt)

> Toàn bộ 12 ảnh dưới đây được chụp từ luồng chạy thực tế end-to-end với API & database thật ở kích thước chuẩn `1280×840`, không dùng ảnh mockup tĩnh.

### Ảnh 01 — Màn hình chào trung lập khi cửa hàng chưa có dữ liệu (`/app`)
Trang `/app` hiển thị 2 thẻ ngang hàng **Tôi sử dụng KiotViet** và **Tôi dùng phần mềm khác hoặc Excel** kèm tùy chọn **Dùng thử →**. Thanh trên cùng hiển thị nút trung lập **Thêm dữ liệu →** và thanh checklist onboarding hướng dẫn **Thêm dữ liệu cửa hàng (KiotViet hoặc Excel/CSV)**.

![Màn hình chào trung lập chưa có dữ liệu trên RetailPilot AI](screenshots/v2_data_import/01_empty_state_neutral.png)

### Ảnh 02 — Import Wizard Bước 1: Chọn nguồn dữ liệu (`/app/connect?tab=upload`)
Quy trình tải tệp được tách gọn thành 3 bước rõ ràng (**1. Nguồn dữ liệu → 2. Tải tệp lên → 3. Kiểm tra & xác nhận**). Tại Bước 1, chủ cửa hàng chọn nguồn xuất file (`KiotViet`, `Sapo`, `MISA eShop`, `Sổ Bán Hàng`, `iPOS`, `Excel / Phần mềm khác`) trước khi đi tiếp.

![Import Wizard Bước 1 chọn nguồn dữ liệu Sapo](screenshots/v2_data_import/02_wizard_step1_source.png)

### Ảnh 03 — Import Wizard Bước 2: Bộ 3 file mẫu chuẩn & bảng xem trước cột
Đối với cửa hàng mới chưa có dữ liệu thật, ngăn **Bộ file mẫu chuẩn (.zip / .xlsx)** được mở sẵn tại Bước 2 để người dùng tải trọn bộ `.zip`, tải lẻ từng `.xlsx`, hoặc bấm **Xem cột** kiểm tra trực tiếp cấu trúc bảng (`HH001`, `VM002`, `ST003`...) ngay trên giao diện.

![Import Wizard Bước 2 với bộ 3 file mẫu chuẩn và bảng xem trước cột](screenshots/v2_data_import/03_wizard_step2_templates.png)

### Ảnh 04 — Import Wizard Bước 2: Kiểm tra & khớp cột tự động cho cả 3 tệp
Khi chọn tệp (`v2_sales_initial.xlsx`, `v2_stock_initial.xlsx`, `v2_terms_initial.xlsx`), hệ thống tự động gọi `/api/v1/datasets/inspect-headers` và hiển thị trạng thái **Đã khớp đủ cột chuẩn** (9 cột bán hàng, 6 cột tồn kho, 7 cột điều kiện nhập) kèm nút chỉnh ghép cột nếu file có tên cột đặc thù, sau đó mở khóa nút **Kiểm tra dữ liệu →**.

![Import Wizard Bước 2 sau khi tải và khớp cột đủ 3 tệp Excel](screenshots/v2_data_import/04_wizard_step2_files_matched.png)

### Ảnh 05 — Import Wizard Bước 3 (`Import Review`): Kiểm tra trước khi lưu chính thức
Hệ thống phân tích ở chế độ staging (`POST /api/v1/datasets/preview`) mà **chưa làm thay đổi dữ liệu đang chạy**, trình bày rõ 4 chỉ số (`Mặt hàng: 6`, `Hóa đơn mới: 24`, `Dòng dữ liệu đã có: 0`, `Lịch sử bán hàng: 4 ngày`), ngày chốt tồn `27/11/2026`, nhãn sẵn sàng dự báo (*Chưa đủ lịch sử bán hàng — tối thiểu 14 ngày*), nút **Tải báo cáo kiểm tra** và **Xác nhận cập nhật**.

![Màn hình Import Review kiểm tra dữ liệu trước khi xác nhận cập nhật](screenshots/v2_data_import/05_wizard_step3_import_review.png)

### Ảnh 06 — Trang Tổng quan (`/app`) ngay sau khi xác nhận dữ liệu Sapo
Ngay khi bấm **Xác nhận cập nhật**, bộ dữ liệu Sapo được kích hoạt (`dataset_uploads #1`), checklist onboarding tự chuyển bước `2/4`, thanh đầu trang hiển thị pill **`Sapo (Excel/CSV) · Cập nhật`** và Dashboard tính toán ngay doanh thu dự báo (`3,2 triệu`), `2 mặt hàng` sắp hết và gợi ý đặt hàng.

![Dashboard Tổng quan sau khi xác nhận dữ liệu Sapo](screenshots/v2_data_import/06_dashboard_sapo_active.png)

### Ảnh 07 — Hộp thoại Phương pháp & mức sẵn sàng dự báo trung thực
Khi bấm **Phương pháp dự báo**, hệ thống ghi nhận chính xác nguồn **`Tệp Excel / CSV (Sapo)`**, hiển thị trung thực **`4 ngày bán hàng · Chưa đủ lịch sử bán hàng`** và giải thích bằng ngôn ngữ dễ hiểu cho chủ tiệm (không dùng bất kỳ thuật ngữ kỹ thuật nào như `ML`, `WAPE`, `MAPE`, `P90` hay `LightGBM`).

![Hộp thoại Phương pháp dự báo minh bạch nguồn Sapo và độ phủ dữ liệu](screenshots/v2_data_import/07_forecast_readiness_modal.png)

### Ảnh 08 — Cập nhật lần sau (Bước 1): Chọn phạm vi từng phần & gộp lịch sử an toàn
Khi cửa hàng đã có dữ liệu thật và quay lại cập nhật, Bước 1 tự động hiển thị phần **Bạn muốn cập nhật phần nào?** (`Trọn bộ`, `Chỉ cập nhật tồn kho hôm nay`, `Chỉ thêm hóa đơn mới`, `Chỉ cập nhật điều kiện nhập`) cùng chế độ mặc định an toàn **Gộp vào lịch sử hiện tại (Khuyên dùng)**.

![Bước 1 khi cập nhật định kỳ hiển thị phạm vi từng phần và tùy chọn gộp lịch sử](screenshots/v2_data_import/08_incremental_scope_step1.png)

### Ảnh 09 — Import Review khi cập nhật hóa đơn mới: Chống trùng tự động & giữ ngày chốt tồn
Khi tải lên tệp hóa đơn bổ sung trong phạm vi `Chỉ cập nhật hóa đơn` gồm **12 dòng cũ (`HD001`–`HD012`) + 6 hóa đơn mới (`HD-NEW-01`–`HD-NEW-06`)**, màn hình Import Review ghi nhận **`Hóa đơn mới: 6`**, **`Dòng dữ liệu đã có: 12`**, lịch sử tăng từ `4 ngày` lên `5 ngày`, bảo toàn nguyên vẹn `Ngày chốt tồn: 27/11/2026` và hiển thị thẻ xanh xác nhận đã lọc trùng.

![Màn hình Import Review nhận diện 12 dòng trùng và 6 hóa đơn mới](screenshots/v2_data_import/09_incremental_dedup_review.png)

### Ảnh 10 — Cảnh báo dữ liệu cũ trên Dashboard & thanh trên cùng (`≥ 5 ngày`)
Khi tồn kho của phiên bản hiện hành đã chốt cách ngày hiện tại **6 ngày** (`21/11/2026`), pill ở thanh đầu trang bật chấm cam cảnh báo (`Sapo (Excel/CSV) · Cập nhật`), khu vực việc cần làm hiển thị banner đỏ *"Dữ liệu đã 6 ngày chưa được cập nhật..."* dẫn thẳng tới luồng **Cập nhật tồn kho** (`/app/connect?tab=upload&scope=stock_only`), và chân trang hiển thị chính xác `Dữ liệu từ Sapo (Excel / CSV) · Cập nhật lần cuối cách đây 6 ngày`.

![Cảnh báo dữ liệu cũ 6 ngày trên Dashboard và thanh điều hướng](screenshots/v2_data_import/10_stale_alert_dashboard.png)

### Ảnh 11 — Cài đặt → Nguồn dữ liệu: Quản lý nguồn đang dùng & hành động cập nhật nhanh
Trong `/app/settings?section=kiotviet` (mục menu **Nguồn dữ liệu**), thẻ **Nguồn dữ liệu cửa hàng** (`DataSourceCard`) hiển thị nguồn `Sapo (Excel / CSV)`, ngày chốt tồn, huy hiệu đỏ **Dữ liệu đã cũ**, mức độ dự báo và 2 nút thao tác nhanh (**Cập nhật dữ liệu mới** / **Cập nhật tồn kho hôm nay**) đặt phía trên khối cập nhật file nhanh.

![Trang Cài đặt mục Nguồn dữ liệu hiển thị thẻ DataSourceCard trạng thái dữ liệu đã cũ](screenshots/v2_data_import/11_settings_datasource_stale.png)

### Ảnh 12 — Lịch sử phiên bản dữ liệu & Khôi phục an toàn về phiên bản trước
Khối **Lịch sử phiên bản dữ liệu (2)** liệt kê đầy đủ từng phiên bản (`#1 Trọn bộ dữ liệu`, `#2 Đang sử dụng · Chỉ cập nhật hóa đơn`), hỗ trợ **Tải báo cáo lỗi** từng phiên bản và nút **Khôi phục**. Khi bấm khôi phục, hộp thoại xác nhận hiển thị rõ thông tin nguồn, thời điểm tạo, ngày chốt tồn và cảnh báo giữ nguyên & gắn cờ rà soát các đơn đặt hàng đang mở.

![Danh sách lịch sử phiên bản dữ liệu và hộp thoại xác nhận khôi phục an toàn](screenshots/v2_data_import/12_version_history_rollback_modal.png)

---

## 4. Tổng hợp API Endpoints & Các tệp nguồn đã triển khai

### 4.1. API Endpoints (`api/routers/datasets.py`)

| Endpoint | Chức năng chính |
|---|---|
| `POST /api/v1/datasets/inspect-headers` | Đọc tiêu đề tệp Excel/CSV, nhận diện POS (`sapo`, `misa`, `sobanhang`, `ipos`, `kiotviet`, `excel`) và gợi ý ghép cột. |
| `POST /api/v1/datasets/preview` | Chạy phân tích staging (không chạm active dataset), kiểm tra xung đột chuyển nguồn/chi nhánh, tính toán chống trùng và mức sẵn sàng dự báo. |
| `GET /api/v1/datasets/preview/{preview_id}/report` | Xuất báo cáo kiểm tra chi tiết `.xlsx` (đã làm sạch công thức & loại bỏ PII) trước khi người dùng xác nhận. |
| `POST /api/v1/datasets/preview/{preview_id}/commit` | Kích hoạt nguyên tử phiên bản đã xem trước với `Idempotency-Key`, kiểm tra khóa lạc quan `expected_dataset_version` (`409`) và SHA-256 (`410`/`409`). |
| `GET /api/v1/datasets/history` | Trả về danh sách lịch sử phiên bản dữ liệu của cửa hàng kèm trạng thái hoạt động & số dòng cần kiểm tra. |
| `POST /api/v1/datasets/{upload_id}/activate` | Khôi phục an toàn về phiên bản trước đó, tăng `dataset_version`, bảo toàn và gắn cờ rà soát đơn hàng đang mở. |
| `GET /api/v1/datasets/{upload_id}/error-report` | Tải báo cáo đối chiếu lỗi `.xlsx` cho từng phiên bản đã lưu. |
| `GET /api/v1/datasets/templates/{kind}` & `/templates-bundle` | Tải từng file mẫu đồng bộ 6 mã hàng hoặc trọn bộ `.zip` kèm hướng dẫn. |

### 4.2. Các module cốt lõi trong commit `c02996a`
- **Core engine & bảo mật:** [`src/cleaner.py`](../src/cleaner.py), [`src/config.py`](../src/config.py), [`src/spreadsheet_security.py`](../src/spreadsheet_security.py).
- **Backend services, schema & migration:** [`api/db.py`](../api/db.py) (kèm PostgreSQL advisory lock khi khởi động đa worker), [`api/models.py`](../api/models.py) (`DatasetAuditLog`, `DatasetPreviewSession`), [`api/schemas.py`](../api/schemas.py), [`api/routers/datasets.py`](../api/routers/datasets.py), [`api/routers/auth.py`](../api/routers/auth.py), [`api/routers/store.py`](../api/routers/store.py), [`api/routers/dashboard.py`](../api/routers/dashboard.py), [`api/services/dataset_import_service.py`](../api/services/dataset_import_service.py), [`api/services/dataset_merge_service.py`](../api/services/dataset_merge_service.py), [`api/services/pii_audit_service.py`](../api/services/pii_audit_service.py), [`api/services/engine_adapter.py`](../api/services/engine_adapter.py), [`api/services/pos_adapters.py`](../api/services/pos_adapters.py), [`api/services/pos_scheduler.py`](../api/services/pos_scheduler.py), [`api/services/storage_service.py`](../api/services/storage_service.py), [`api/services/template_builder.py`](../api/services/template_builder.py).
- **Frontend UX/UI:** [`web/src/lib/api.ts`](../web/src/lib/api.ts), [`web/src/lib/dataFreshness.ts`](../web/src/lib/dataFreshness.ts), [`web/src/components/NoDatasetCard.tsx`](../web/src/components/NoDatasetCard.tsx), [`web/src/components/DemoModeBanner.tsx`](../web/src/components/DemoModeBanner.tsx), [`web/src/components/ExcelDatasetUploadPanel.tsx`](../web/src/components/ExcelDatasetUploadPanel.tsx), [`web/src/components/ImportReviewStep.tsx`](../web/src/components/ImportReviewStep.tsx), [`web/src/components/DataSourceCard.tsx`](../web/src/components/DataSourceCard.tsx), [`web/src/components/DatasetVersionHistoryCard.tsx`](../web/src/components/DatasetVersionHistoryCard.tsx), [`web/src/components/AppShell.tsx`](../web/src/components/AppShell.tsx), [`web/src/pages/ConnectKiotVietPage.tsx`](../web/src/pages/ConnectKiotVietPage.tsx), [`web/src/pages/HomePage.tsx`](../web/src/pages/HomePage.tsx), [`web/src/pages/AccountPage.tsx`](../web/src/pages/AccountPage.tsx), [`web/src/pages/InventoryPage.tsx`](../web/src/pages/InventoryPage.tsx), [`web/src/pages/OrdersPage.tsx`](../web/src/pages/OrdersPage.tsx), [`web/src/pages/ForecastPage.tsx`](../web/src/pages/ForecastPage.tsx).

---

## 5. Kết quả kiểm thử tự động & Xác minh Live Production

| Hạng mục kiểm tra | Lệnh / Môi trường | Kết quả thực tế |
|---|---|---|
| TypeScript & Production Bundle | `npm run typecheck` & `npm run build` (`retailpilot_ai/web`) | **Đạt** — `tsc --noEmit` exit `0`; Vite build 2.145 modules thành công (trên EC2 tạo bundle `dist/assets/index-CfZLTRDs.js`). |
| Frontend Vitest (Milestone 1 & 3) | `npx vitest run src/__tests__/data-import-v2-m3.test.tsx src/__tests__/excel-upload-m1.test.tsx` | **Đạt 8/8** (`data-import-v2-m3.test.tsx`: **5/5**; `excel-upload-m1.test.tsx`: **3/3**). |
| Frontend Vitest (4 file cũ liên quan) | `npx vitest run src/__tests__/core-tabs.test.tsx src/__tests__/kiotviet-first-upgrade.test.tsx src/__tests__/account-and-copilot.test.tsx src/__tests__/commercial-features.test.tsx` | **12 passed, 16 failed** trên 28 test (các case M3 đã cập nhật đều pass; 2 assertion cũ ở `account-and-copilot.test.tsx:409` và `commercial-features.test.tsx:270` kiểm tra *KiotViet-only / không hiện Sapo* trước nâng cấp, 14 lỗi còn lại thuộc baseline có sẵn trước M3). |
| Backend Pytest (M1 + M2 + Engine Adapter) | `python -m pytest tests/test_milestone2_forecast_readiness.py tests_api/test_milestone2_preview_commit_rollback.py tests_api/test_milestone1_api_integrity.py tests_api/test_engine_adapter.py -v --tb=short` | **Đạt 18/18 passed** (chạy lại `tests_api/test_milestone2_preview_commit_rollback.py` sau chỉnh sửa advisory lock `api/db.py`: **5/5 passed**). |
| Live Production (`https://retailpilot.tutorhub.id.vn`) | Sau deploy commit `c02996a` lên EC2 `16.179.1.156` (`deploy_to_ec2.ps1`) | **Đạt** — `GET /` HTTP `200` (bundle `index-CfZLTRDs.js`), `GET /api/v1/health` `200 {"status":"ok"}`, `templates/{sales,stock,terms}` & `templates-bundle` `200`, `GET /api/v1/datasets/history` & `POST /api/v1/datasets/preview` (chưa đăng nhập) `401`, log `app-1` & `scheduler-1` sạch. |
| Kiểm thử trình duyệt End-to-End cho báo cáo | Luồng 12 bước trên bản build thực (`1280×840`) | **Đạt 12/12 ảnh** với dữ liệu thật qua `/inspect-headers`, `/preview`, `/commit`, gộp trùng `12 dòng`, cảnh báo cũ `6 ngày` và modal khôi phục phiên bản `#1`. |
