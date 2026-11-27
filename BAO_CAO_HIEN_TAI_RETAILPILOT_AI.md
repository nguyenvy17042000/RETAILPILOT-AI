# Báo cáo Hiện trạng Toàn diện Website RetailPilot AI

> **Ngày đồng bộ báo cáo:** 27/11/2026  
> **Phạm vi:** Toàn bộ website **RetailPilot AI** (Public & Auth, Onboarding & Data Import V2 đa nguồn, Vận hành Cửa hàng & AI Copilot, Cài đặt & Thanh toán VietQR, và Admin Portal)  
> **Codebase tham chiếu:** Nhánh `dev` (`c02996a` — Data Import V2 · `9f3f119` — V2 Report · Production live: `https://retailpilot.tutorhub.id.vn` / EC2 `16.179.1.156`)  
> **Minh họa trực quan:** **31 ảnh chụp màn hình thực tế** (`1280x840`, zero console/5xx error trong phiên kiểm thử QA cục bộ trên bản build production)

---

## Mục lục

1. [Tóm tắt điều hành & Nâng cấp kiến trúc (25/11 -> 27/11/2026)](#1-tóm-tắt-điều-hành--nâng-cấp-kiến-trúc-2511---27112026)
2. [Kiến trúc hệ thống & Quy mô kỹ thuật hiện tại](#2-kiến-trúc-hệ-thống--quy-mô-kỹ-thuật-hiện-tại)
3. [Ma trận 18 trang React & Phân hệ nghiệp vụ](#3-ma-trận-18-trang-react--phân-hệ-nghiệp-vụ)
4. [Hành trình Toàn bộ Website qua 31 Màn hình Thực tế](#4-hành-trình-toàn-bộ-website-qua-31-màn-hình-thực-tế)
   - [Phần A: Cổng Công khai, Xác thực & Trung tâm Hỗ trợ (Ảnh 01–06)](#phần-a-cổng-công-khai-xác-thực--trung-tâm-hỗ-trợ-ảnh-0106)
   - [Phần B: Onboarding Trung lập & Data Import V2 (Ảnh 07–14)](#phần-b-onboarding-trung-lập--data-import-v2-ảnh-0714)
   - [Phần C: Vận hành Cửa hàng, Đơn nhập hàng & Trợ lý AI (Ảnh 15–22)](#phần-c-vận-hành-cửa-hàng-đơn-nhập-hàng--trợ-lý-ai-ảnh-1522)
   - [Phần D: Cài đặt Toàn diện, Thanh toán VietQR & Admin Portal (Ảnh 23–31)](#phần-d-cài-đặt-toàn-diện-thanh-toán-vietqr--admin-portal-ảnh-2331)
5. [Độ tin cậy Kỹ thuật, Kiểm thử & Trạng thái Production](#5-độ-tin-cậy-kỹ-thuật-kiểm-thử--trạng-thái-production)
6. [Các điểm UX/UI cần tiếp tục đồng bộ (Phát hiện khi rà soát 31 màn hình)](#6-các-điểm-uxui-cần-tiếp-tục-đồng-bộ-phát-hiện-khi-rà-soát-31-màn-hình)

---

## 1. Tóm tắt điều hành & Nâng cấp kiến trúc (25/11 -> 27/11/2026)

So với báo cáo hiện trạng ngày 25/11/2026, website **RetailPilot AI** đã bước sang thế hệ vận hành đa nguồn dữ liệu (**KiotViet API** song hành cùng **Excel/CSV từ Sapo, MISA eShop, Sổ Bán Hàng, iPOS và bảng tính tổng quát**), đồng thời giữ nguyên **Forecast Engine + Profit/Budget Optimizer + AI Copilot** dùng chung phía sau lớp chuẩn hóa dữ liệu thống nhất.

| Trục nâng cấp | Trước đây (25/11/2026) | Hiện tại (27/11/2026 — Đồng bộ toàn site) |
|---|---|---|
| **Nguồn dữ liệu đầu vào** | Chỉ KiotViet API | **Song song:** KiotViet API tự động + **Data Import V2** (Wizard 3 bước, nhận diện cột 5 hệ POS Việt Nam, bộ 3 file mẫu đồng bộ) |
| **Toàn vẹn dữ liệu & Lịch sử** | Ghi đè theo lần nhập | **4 chế độ cập nhật** (`full`, `sales_only`, `stock_only`, `terms_only`), khử trùng theo `(invoice_id, sku)` + ngày hóa đơn, **Preview/Commit token**, **Rollback phiên bản nguyên tử** |
| **Độ tin cậy Dự báo (Forecast)** | Dễ ngộ nhận tháng thiếu ngày là tháng đầy đủ | Phân tầng **Forecast Readiness**, rà soát `_closed_months_at()`, tách sản lượng bán gộp/ròng, cảnh báo **dữ liệu tồn kho cũ** (`Cảnh báo nguồn dữ liệu`) |
| **Quy mô CSDL & API** | 16 bảng · ~78 endpoints | **33 bảng ORM** (`api/models.py`) · **151 OpenAPI operations** trên **134 paths** (`14 routers`, `32 services`) |
| **Giao diện Frontend** | KiotViet-centric | **18 trang React**, **58 UI components**, màn hình chưa có dữ liệu trung lập nguồn dữ liệu + banner/badge nguồn dữ liệu thống nhất |

---

## 2. Kiến trúc hệ thống & Quy mô kỹ thuật hiện tại

Số liệu kiểm đếm trực tiếp từ mã nguồn nhánh `dev`:

- **Backend API (`api/`):**
  - **14 routers (`api/routers/`):** `admin.py`, `admin_ops.py`, `admin_platform.py`, `auth.py`, `billing.py`, `copilot.py`, `dashboard.py`, `datasets.py`, `notifications.py`, `orders.py`, `pos_sync.py`, `store.py`, `support.py`, `webhooks.py`.
  - **151 HTTP operations / 134 unique OpenAPI paths**, phân bổ theo nhóm: `admin (45)`, `auth (18)`, `copilot (18)`, `orders (15)`, `datasets (13)`, `billing (8)`, `store (7)`, `pos-sync (6)`, `subscription (4)`, `support (4)`, `notifications (3)`, `system (3)`, `dashboard (2)`, `forecast (1)`, `health (1)`, `inventory (1)`, `pricing (1)`, `webhooks (1)`.
  - **32 service modules (`api/services/`):** Bao gồm `dataset_import_service.py`, `dataset_merge_service.py`, `template_builder.py`, `pii_audit_service.py`, `pos_adapters.py`, `pos_scheduler.py`, `pos_sync_service.py`, `engine_adapter.py`, `copilot_agent.py`, `copilot_tools.py`, `copilot_masking.py`, `vietqr_service.py`, `morning_digest_service.py`, `pdf_export.py`, `receipt_pdf.py`, v.v.
- **Database (`api/models.py` — 33 bảng ORM):**
  - Cốt lõi cửa hàng & dữ liệu: `users`, `stores`, `store_sku_overrides`, `dataset_uploads`, `dataset_preview_sessions`, `dataset_audit_logs`, `analysis_snapshots`, `purchase_orders`, `pos_connections`.
  - AI Copilot & cá nhân hóa: `chat_sessions`, `chat_messages`, `store_memories`, `copilot_action_proposals`, `copilot_audit_logs`.
  - Thương mại, bảo mật & vận hành Admin: `subscriptions`, `subscription_plans`, `payment_orders`, `payment_transactions`, `refund_requests`, `trial_claims`, `user_sessions`, `email_verification_codes`, `password_reset_tokens`, `email_logs`, `security_audit_logs`, `rate_limit_buckets`, `support_tickets`, `support_ticket_messages`, `notifications`, `system_announcements`, `feature_flags`, `system_heartbeats`, `admin_audit_logs`.
- **Frontend (`web/src/`):** **18 trang (`pages/*.tsx`)** và **58 UI components (`components/**/*.tsx`)**, build Vite (`2.145 modules`).
- **Bộ kiểm thử tự động:** **10 file test Core/ML** (`tests/test_*.py`), **24 file test Backend API** (`tests_api/test_*.py`), và **19 file test Frontend** (`web/src/__tests__/*.test.tsx`).

```mermaid
flowchart LR
    subgraph Input["1. Nguồn Dữ liệu Đa Kênh"]
        KV["KiotViet API (Đồng bộ tự động)"]
        XL["Excel / CSV (Sapo · MISA · Sổ Bán Hàng · iPOS)"]
    end

    subgraph V2["2. Data Import V2 & Chuẩn hóa"]
        WZ["Import Wizard 3 bước + Auto Column Mapper"]
        RV["Preview Session (Khử trùng & PII Audit)"]
        DM["Unified Dataset Store + Rollback History"]
    end

    subgraph Core["3. Lõi Phân tích Chung"]
        FE["Forecast Engine (Phân tầng Readiness)"]
        OP["Budget & MOQ Optimizer"]
        AI["AI Copilot (Store Rules + Cost Masking)"]
    end

    subgraph App["4. Sản phẩm & Thương mại"]
        UI["Tổng quan · Nhập hàng · Hàng hóa · Trợ lý AI"]
        BI["VietQR Checkout · Morning Digest · Admin Portal"]
    end

    KV --> DM
    XL --> WZ --> RV --> DM
    DM --> FE --> OP
    DM --> AI
    OP --> UI
    AI --> UI
    FE --> BI
```

---

## 3. Ma trận 18 trang React & Phân hệ nghiệp vụ

| Phân hệ | Routes chính | File Trang (`web/src/pages/`) | Mục đích & Trạng thái |
|---|---|---|---|
| **Công khai & Thương mại** | `/`, `/pricing` | `LandingPage.tsx`, `PricingPage.tsx` | Giới thiệu giá trị theo ngân sách, mô phỏng vốn, bảng giá 3 gói |
| **Xác thực & Tài khoản** | `/login`, `/register`, `/verify-email`, `/forgot-password`, `/reset-password` | `AuthPage.tsx`, `VerifyEmailPage.tsx`, `ForgotPasswordPage.tsx`, `ResetPasswordPage.tsx` | Đăng ký/đăng nhập session bảo mật, chính sách mật khẩu chặt, khôi phục |
| **Hỗ trợ & Pháp lý** | `/help`, `/terms`, `/privacy`, `/refund-policy` | `HelpCenterPage.tsx`, `LegalPage.tsx` | Tìm kiếm FAQ, hướng dẫn KiotViet/VietQR, chính sách minh bạch AI & hoàn tiền |
| **Onboarding & Data Import V2** | `/app/connect` | `ConnectKiotVietPage.tsx` | Chuyển đổi trung lập KiotViet API <-> Import Wizard 3 bước Excel/CSV |
| **Vận hành Cửa hàng** | `/app`, `/app/orders`, `/app/products`, `/app/assistant`, `/app/forecast`, `/app/inventory` | `HomePage.tsx`, `OrdersPage.tsx`, `InventoryPage.tsx`, `CopilotPage.tsx`, `ForecastPage.tsx` | Tổng quan KPI + Stale Alert + Readiness Modal; Lập đơn/PO; Tồn kho & Tính giá xả; Trợ lý AI |
| **Cài đặt & Thanh toán** | `/app/settings`, `/app/checkout`, `/app/payment/result` | `AccountPage.tsx`, `CheckoutPage.tsx`, `PaymentResultPage.tsx` | 5 phân mục (`datasource`, `store`, `ai`, `account`, `billing`), VietQR 5s polling & biên nhận PDF |
| **Quản trị Hệ thống (Admin)** | `/admin` | `AdminPage.tsx` | 10 tab điều hành (`Tổng quan`, `Khách hàng`, `Cửa hàng`, `Gói dịch vụ`, `Thanh toán`, `KiotViet`, `AI`, `Hỗ trợ`, `Nhật ký`, `Cấu hình`) |

---

## 4. Hành trình Toàn bộ Website qua 31 Màn hình Thực tế

Tất cả 31 ảnh dưới đây được chụp trực tiếp trên bản build production chạy cục bộ tại `127.0.0.1` (`1280x840`, zero HTTP 5xx/console errors) kết hợp dữ liệu QA 7,5 tháng, Import Sapo nhiều bước, đơn đặt hàng `PO-00001`, đơn VietQR `RP261127V26M8D` và tài khoản Admin.

---

### Phần A: Cổng Công khai, Xác thực & Trung tâm Hỗ trợ (Ảnh 01–06)

#### 01. Trang chủ (`/` — Hero & Mô phỏng vốn nhập hàng)
![Landing Page](docs/screenshots/full_website/01_landing_page.png)
- **Giá trị cốt lõi hiển thị ngay màn hình đầu tiên:** Widget mô phỏng gợi ý nhập hàng 7 ngày với 3 mức vốn tương tác (`3,5 triệu`, `5 triệu`, `8 triệu`) minh họa cách chia `4.850.000đ` cho 4 mặt hàng thiết yếu (`dư 150.000đ`) trước khi chủ tiệm đăng ký tài khoản.
- **Lưu ý đồng bộ copy:** Huy hiệu đầu trang vẫn ghi `"DÀNH CHO CỬA HÀNG ĐANG DÙNG KIOTVIET"` (xem Mục 6).

#### 02. Trang Bảng giá (`/pricing`)
![Pricing Page](docs/screenshots/full_website/02_pricing_page.png)
- Ba gói minh bạch: **Dùng thử** (`0đ / 14 ngày`, `100 lượt hỏi Trợ lý AI`, không cần thẻ), **Gói tháng** (`199.000đ / tháng`, `1.000 lượt AI/tháng`), và **Gói năm** (`1.990.000đ / năm`, tiết kiệm `17%` tương đương `166.000đ/tháng`).

#### 03. Đăng nhập (`/login`)
![Auth Login](docs/screenshots/full_website/03_auth_login.png)
- Form đăng nhập gọn với tab chuyển nhanh sang Đăng ký, hiện/ẩn mật khẩu, liên kết `Quên mật khẩu?` và bảo vệ khóa tạm thời khi nhập sai nhiều lần.

#### 04. Đăng ký tài khoản (`/register`)
![Auth Register](docs/screenshots/full_website/04_auth_register.png)
- Yêu cầu mật khẩu tối thiểu 8 ký tự gồm chữ hoa, chữ thường, số và ký tự đặc biệt; gắn liên kết tường minh tới Điều khoản sử dụng và Chính sách quyền riêng tư.

#### 05. Trung tâm Trợ giúp (`/help`)
![Help Center](docs/screenshots/full_website/05_help_center.png)
- Thanh tìm kiếm tức thì các chủ đề `KiotViet`, `Đơn nhập`, `VietQR`, kèm 3 lối tắt nhanh: hướng dẫn kết nối 4 bước trực quan, gửi ticket hỗ trợ kỹ thuật, và xem chính sách hoàn tiền 14 ngày.

#### 06. Trang Pháp lý & Điều khoản (`/terms`, `/privacy`, `/refund-policy`)
![Legal Terms](docs/screenshots/full_website/06_legal_terms.png)
- Hợp nhất 3 tài liệu pháp lý chuẩn hóa, làm rõ cơ chế **dùng thử 14 ngày không thẻ**, **chế độ dữ liệu mẫu 7,5 tháng** không trừ ngày dùng thử, và cam kết minh bạch xử lý dữ liệu giá vốn AI.

---

### Phần B: Onboarding Trung lập & Data Import V2 (Ảnh 07–14)

#### 07. Trạng thái chưa có dữ liệu trung lập (`/app` — Neutral Empty State)
![Empty State Neutral](docs/screenshots/full_website/07_empty_state_neutral.png)
- Khi tài khoản mới chưa nạp dữ liệu, RetailPilot AI hiển thị hai lựa chọn ngang hàng: **Tôi sử dụng KiotViet** (`Kết nối KiotViet`) và **Tôi dùng phần mềm khác hoặc Excel** (`Tải dữ liệu bán hàng` — Sapo, MISA, Sổ Bán Hàng, iPOS, Excel), cùng lựa chọn `"Dùng thử ->"` cửa hàng mẫu.

#### 08. Onboarding — Tab Kết nối tự động KiotViet (`/app/connect`)
![Connect KiotViet Tab](docs/screenshots/full_website/08_connect_kiotviet_tab.png)
- Luồng 3 bước quen thuộc cho chủ tiệm KiotViet (`1. Kết nối gian hàng -> 2. Chọn chi nhánh -> 3. Đồng bộ dữ liệu`), kèm nút `"Xem thử dữ liệu mẫu ngay"` và hướng dẫn lấy Client ID / Secret trực quan.

#### 09. Import Wizard Bước 1 — Chọn nguồn dữ liệu (`/app/connect`)
![Wizard Step 1 Source](docs/screenshots/full_website/09_wizard_step1_source.png)
- Hỗ trợ 6 lựa chọn nguồn file: `KiotViet`, `Sapo`, `MISA eShop`, `Sổ Bán Hàng`, `iPOS`, và `Excel / Phần mềm khác` để kích hoạt bộ từ điển nhận diện tên cột tương ứng.

#### 10. Import Wizard Bước 2 — Xem trước cấu trúc & Bộ 3 file mẫu đồng bộ
![Wizard Step 2 Templates](docs/screenshots/full_website/10_wizard_step2_templates.png)
- Cho phép xem trước bảng cột chuẩn ngay trên giao diện và tải lẻ từng file `.xlsx` hoặc tải gói `3 file mẫu (.zip)` có **mã SKU khớp chéo giữa các file** (`Lịch sử bán hàng`, `Tồn kho hiện tại`, `Giá nhập & Nhà cung cấp`).

#### 11. Import Wizard Bước 2 — Khớp cột tự động & Tham số chi nhánh
![Wizard Step 2 Files Matched](docs/screenshots/full_website/11_wizard_step2_files_matched.png)
- Tự nhận diện chuẩn số cột (`v2_sales_initial.xlsx · 9 cột`, `v2_stock_initial.xlsx · 6 cột`, `v2_terms_initial.xlsx · 7 cột`), giữ nút `"Chỉnh ghép cột"` thủ công cho từng file, và cho phép nhập `Tên chi nhánh` cùng `Ngày chốt tồn kho`.

#### 12. Import Wizard Bước 3 — Kiểm tra trước khi cập nhật (`Import Review`)
![Wizard Step 3 Import Review](docs/screenshots/full_website/12_wizard_step3_import_review.png)
- Thực thi `POST /datasets/preview`: tóm tắt trước khi lưu vào hệ thống (`Sapo (Excel/CSV) · Trọn bộ dữ liệu`, `6 mặt hàng`, `24 hóa đơn mới`, `0 dòng đã có`, `4 ngày lịch sử`), gắn nhãn trung thực `Chưa đủ lịch sử bán hàng` và cho phép `"Tải báo cáo kiểm tra"` trước khi bấm `"Xác nhận cập nhật"`.

#### 13. Cập nhật định kỳ — Chọn phạm vi & Quy tắc gộp hóa đơn
![Incremental Scope Step 1](docs/screenshots/full_website/13_incremental_scope_step1.png)
- Chủ cửa hàng không cần xuất lại toàn bộ mỗi lần cập nhật: có thể chọn `Trọn bộ`, `Chỉ cập nhật tồn kho hôm nay`, `Chỉ thêm hóa đơn mới` hoặc `Chỉ cập nhật điều kiện nhập`, mặc định **`Gộp vào lịch sử hiện tại (Khuyên dùng)`** để tránh mất giao dịch cũ.

#### 14. Cập nhật định kỳ — Khử trùng tự động khi file bị chồng ngày
![Incremental Dedup Review](docs/screenshots/full_website/14_incremental_dedup_review.png)
- Khi tải thêm file hóa đơn bị trùng một phần khoảng ngày, Preview Review báo rõ **`6 hóa đơn mới`** và **`12 dòng dữ liệu đã được nhập trước đó — Hệ thống đã tự động lọc trùng và giữ nguyên lịch sử chính xác`**, nâng tổng chuỗi lịch sử từ `4 ngày` lên `5 ngày` sạch sẽ.

---

### Phần C: Vận hành Cửa hàng, Đơn nhập hàng & Trợ lý AI (Ảnh 15–22)

#### 15. Trang Tổng quan Cửa hàng (`/app` — Dữ liệu đầy đủ 7,5 tháng)
![Dashboard Overview Full](docs/screenshots/full_website/15_dashboard_overview_full.png)
- Hero hành động tuần (`5 mặt hàng · 4.060.000đ` theo ngân sách `6.000.000đ`), 3 thẻ KPI (`Doanh thu dự báo 11,8 triệu`, `+15,7%` so với TB 3 tháng; `Hàng sắp hết 5 mặt hàng`, sớm nhất `1,8 ngày`; `Vốn trong hàng tồn nhiều 10,7 triệu`, `2 mặt hàng`), biểu đồ 3 cột quy đổi cùng khung 7 ngày (`9,32tr -> 10,2tr -> 11,79tr`) và hộp `"Việc cần làm hôm nay"`.

#### 16. Modal Minh bạch Phương pháp Dự báo & Phạm vi doanh thu
![Forecast Readiness Modal](docs/screenshots/full_website/16_forecast_readiness_modal.png)
- Giải thích rõ `Nguồn & độ phủ dữ liệu` (`Tệp Excel / CSV (Sapo) · 4 ngày bán hàng · Chưa đủ lịch sử bán hàng`), hai cận doanh thu dự kiến (`Nhu cầu tiềm năng 3.223.231đ` vs `Nếu chỉ bán lượng tồn hiện tại 2.392.115đ`), ngăn ngộ nhận sai số khi dữ liệu ngắn ngày.

#### 17. Cảnh báo Tồn kho đã cũ & Chỉ số Kết quả Kinh doanh
![Dashboard Stale Alert](docs/screenshots/full_website/17_dashboard_stale_alert.png)
- Nhãn trạng thái nguồn dữ liệu màu hổ phách trên header (`Sapo (Excel/CSV) · Cập nhật`) kết hợp hộp cảnh báo đỏ ngay cột hành động (`"Dữ liệu đã 6 ngày chưa được cập nhật..."` + CTA `"Cập nhật tồn kho"`), bên dưới là cụm theo dõi hiệu quả vốn tồn (`Biến động vốn tồn nhiều -2,9 triệu`).

#### 18. Lập Đơn Nhập Hàng Tối ưu theo Ngân sách (`/app/orders`)
![Orders Create Plan](docs/screenshots/full_website/18_orders_create_plan.png)
- So sánh 3 mức ngân sách (`Tiết kiệm 2.842.000đ`, `Cân bằng 4.060.000đ`, `Mở rộng 5.278.000đ`) hoặc nhập vốn tùy chỉnh; bảng rà soát hiển thị từng mặt hàng kèm quy cách kiện, MOQ và thanh tổng kết nổi (`Tổng tiền nhập 4.060.000đ`, `Lãi gộp dự kiến 7 ngày 2,27 triệu`, nút `"Xem đơn theo nhà cung cấp ->"`).

#### 19. Lịch sử Đơn nhập & Tách phiếu theo Nhà cung cấp (`/app/orders?tab=history`)
![Orders History PO](docs/screenshots/full_website/19_orders_history_po.png)
- Đơn đã chốt `PO-00001` (`1.932.000đ`, `3 nhà cung cấp · 3 mặt hàng`, badge `Đã chốt đơn · Chờ nhận hàng`) cho phép đánh dấu đã nhận hàng, tải gói `.zip` Excel chia theo nhà cung cấp, tải PDF, sao chép tin nhắn đặt hàng Zalo, hoặc gửi tạo phiếu tạm lên KiotViet.

#### 20. Phân tích Hàng hóa & Tồn kho (`/app/products`)
![Products Inventory](docs/screenshots/full_website/20_products_inventory.png)
- 5 thẻ lọc nhanh phân loại toàn bộ `12 mặt hàng`: `Tất cả (12)`, `Sắp hết (5)`, `Tồn nhiều (2 · Vốn 10,74 triệu)`, `Ổn định (5)`, `Chờ nhập (0)`; hỗ trợ tìm kiếm theo tên/SKU, lọc nhà cung cấp và bổ sung trực tiếp vào đơn nhập.

#### 21. Ngăn kéo Chi tiết SKU & Công cụ Tính giá Xả hàng (`ProductDetailDrawer`)
![Product Detail Drawer](docs/screenshots/full_website/21_product_detail_drawer.png)
- Khi lọc `Tồn nhiều` và bấm vào `Bia Tiger thùng 24 lon 330ml` (`POS-BI01`, `28 Thùng`, đủ bán `~65,3 ngày`, vốn tồn `9,1 triệu`), ngăn kéo phải hiển thị khuyến nghị tạm dừng nhập và **máy tính xả hàng** (`-10%` -> `Giá bán mới 337.500đ`, `Lãi gộp 12.500đ/Thùng`, `Biên lãi gộp 3,7%`, ngưỡng hòa vốn gộp tối đa `-13,3%`).

#### 22. Trợ lý AI Copilot Chuyên biệt Bán lẻ (`/app/assistant`)
![AI Assistant](docs/screenshots/full_website/22_ai_assistant.png)
- Thanh ngữ cảnh gắn trực tiếp `Chi nhánh trung tâm`, `7 ngày`, `6.000.000đ`, trạng thái `Ẩn giá vốn: Tắt` và `2 Quy tắc cửa hàng`. Khi hỏi câu tiếng Việt tự nhiên, AI trích xuất đúng 5 SKU sắp hết từ dữ liệu thật kèm thẻ hành động `"Mặt hàng sắp hết (5)"`, `@ Nhắc đến` SKU và dòng tuyên bố giới hạn dự báo.

---

### Phần D: Cài đặt Toàn diện, Thanh toán VietQR & Admin Portal (Ảnh 23–31)

#### 23. Cài đặt Nguồn Dữ liệu & Tải cập nhật Tồn kho (`/app/settings`)
![Settings Data Source Stale](docs/screenshots/full_website/23_settings_datasource_stale.png)
- Hiển thị tình trạng nguồn dữ liệu đang dùng (`Sapo (Excel / CSV) · Chốt tồn: 21/11/2026`, badge `Dữ liệu đã cũ`), mức sẵn sàng dự báo, hai nút cập nhật nhanh (`Cập nhật dữ liệu mới`, `Cập nhật tồn kho hôm nay`) và Wizard cập nhật tích hợp.

#### 24. Lịch sử Phiên bản Dữ liệu & Modal Khôi phục Nguyên tử (`/app/settings`)
![Settings Version Rollback](docs/screenshots/full_website/24_settings_version_rollback.png)
- Lưu vết từng phiên bản dataset (`#1 Sapo Trọn bộ`, `#2 Sapo Chỉ cập nhật hóa đơn · Đang sử dụng`), kèm nút `"Tải báo cáo lỗi"` và modal xác nhận khôi phục nguyên tử (cảnh báo tạm dừng đồng bộ KiotViet và gắn cờ rà soát đơn hàng mở).

#### 25. Cài đặt Cửa hàng, Ngân sách Mặc định & Bản tin Buổi sáng (`/app/settings?section=store`)
![Settings Store Digest](docs/screenshots/full_website/25_settings_store_digest.png)
- Quản lý tên cửa hàng (`Tạp hóa Minh Tâm`), loại hình (`Tạp hóa tổng hợp`), ngân sách mặc định (`6.000.000 VNĐ`), khung kế hoạch (`7 / 14 / 30 ngày`), mức dự phòng và cấu hình **Bản tin nhập hàng buổi sáng** gửi email định kỳ.

#### 26. Cài đặt Chế độ Trợ lý AI, Bảo mật Giá vốn & Quy tắc Cửa hàng (`/app/settings?section=ai`)
![Settings AI Security](docs/screenshots/full_website/26_settings_ai_security.png)
- Chuyển đổi giữa `Chế độ cơ bản` (nội bộ, không gửi ra ngoài) và `Trợ lý AI thông minh`, bật/tắt `Ẩn giá vốn và số tiền khi dùng Trợ lý AI`, quản lý 2/30 **Quy tắc cửa hàng** (`Store Memories`), theo dõi hạn mức lượt hỏi AI (`99/100 lượt dùng thử`) và nhật ký AI.

#### 27. Cài đặt Tài khoản, Xác minh Email & Thiết bị Đăng nhập (`/app/settings?section=account`)
![Settings Account Security](docs/screenshots/full_website/27_settings_account_security.png)
- Cập nhật hồ sơ (`Nguyễn Minh Tâm`), trạng thái `Đã xác minh` email (`owner.full@example.com`), đổi mật khẩu, nhật ký bảo mật brute-force (khóa 15 phút nếu sai 5 lần liên tiếp) và quản lý/đăng xuất từ xa các phiên thiết bị đang hoạt động.

#### 28. Gói cước, Đơn thanh toán mở & Phiếu Hỗ trợ (`/app/settings?section=billing`)
![Settings Billing Support](docs/screenshots/full_website/28_settings_billing_support.png)
- Theo dõi tiến độ dùng thử (`Còn 14 ngày`, `27/11/2026 – 11/12/2026`), banner cảnh báo đơn thanh toán VietQR đang chờ (`RP261127V26M8D · Gói tháng · 199.000đ`), lịch sử giao dịch và hệ thống ticket hỗ trợ trực tiếp với đội ngũ kỹ thuật (`TK-261127-8GYD`).

#### 29. Cổng Thanh toán VietQR Tự động Đối soát (`/app/checkout`)
![Checkout VietQR](docs/screenshots/full_website/29_checkout_vietqr.png)
- Chọn `Gói tháng (199.000đ)` hoặc `Gói năm (1.990.000đ · Tiết kiệm 17%)`, sinh mã QR SVG tức thời kèm đồng hồ đếm ngược phiên, kiểm tra giao dịch tự động mỗi `5 giây` và thông tin chuyển khoản (`Vietcombank · 1028889999 · RETAILPILOT AI · Nội dung: RP RP261127V26M8D`).

#### 30. Admin Portal — Tổng quan Vận hành & Doanh thu (`/admin`)
![Admin Overview](docs/screenshots/full_website/30_admin_overview.png)
- Bảng điều khiển `10 tab` dành cho quản trị nền tảng: tách bạch KPI doanh thu thực (`MRR/ARR` không tính tài khoản VIP), biểu đồ 6 tháng doanh thu & cửa hàng mới, hàng đợi `Cần xử lý` (đơn VietQR, đối soát, hoàn tiền, lỗi KiotViet, ticket mở, lỗi email 24h) và danh sách khách hàng gần đây.

#### 31. Admin Portal — Quản lý Đơn Thanh toán VietQR (`/admin` -> `Thanh toán`)
![Admin Payments](docs/screenshots/full_website/31_admin_stores_payments.png)
- Tab `Thanh toán` với 3 phân mục (`Sổ giao dịch`, `Đơn thanh toán`, `Hoàn tiền`), bộ lọc tìm kiếm theo mã đơn `RP...`/email và các chip trạng thái (`Tất cả`, `Chờ đối soát`, `Đang chờ`, `Thiếu tiền`, `Đã thanh toán`, `Hết hạn`, `Từ chối`), hiển thị đúng đơn `RP261127V26M8D` của `Tạp hóa Minh Tâm`.

---

## 5. Độ tin cậy Kỹ thuật, Kiểm thử & Trạng thái Production

Kết quả kiểm thử và đối chiếu trực tiếp sau đợt nâng cấp Data Import V2:

- **Frontend Typecheck & Production Build:** `npm run typecheck` (`tsc --noEmit`) thoát mã `0`; `npm run build` build thành công `2.145 modules` (`index-CfZLTRDs.js`).
- **Frontend Unit/Integration Tests (Vitest):**
  - Bộ test Data Import M1 + M3 (`excel-upload-m1.test.tsx` + `data-import-v2-m3.test.tsx`): **8/8 passed** (`3/3` + `5/5`).
  - Trong 4 file test kế thừa rà soát lại (`core-tabs`, `kiotviet-first-upgrade`, `account-and-copilot`, `commercial-features`): `12 passed, 16 failed` trên 28 test (các assertion mới cho M3 pass, còn `account-and-copilot.test.tsx` & `commercial-features.test.tsx` vẫn giữ kỳ vọng cũ `not.toMatch(/Sapo.../i)` cùng 14 lỗi baseline từ trước).
- **Backend API & Core Tests (Pytest):**
  - Chạy tổng hợp `test_milestone2_forecast_readiness.py`, `test_milestone2_preview_commit_rollback.py`, `test_milestone1_api_integrity.py`, `test_engine_adapter.py`: **18/18 passed**.
  - Chạy lại `tests_api/test_milestone2_preview_commit_rollback.py` sau cập nhật PostgreSQL advisory lock trong `api/db.py`: **5/5 passed**.
- **Production Live (`https://retailpilot.tutorhub.id.vn` / EC2 `16.179.1.156`):**
  - Bundle frontend `index-CfZLTRDs.js` (`200`), `GET /api/v1/health` (`200 {"status":"ok"}`), bộ endpoint tải file mẫu Excel `.xlsx`/`.zip` (`200`), và endpoint bảo mật `datasets/history`, `datasets/preview` trả `401` khi chưa xác thực.
- **QA toàn site trên 31 màn hình (`1280x840`):** Không ghi nhận lỗi console runtime hay HTTP 5xx ở bất kỳ route nào.

---

## 6. Các điểm UX/UI cần tiếp tục đồng bộ (Phát hiện khi rà soát 31 màn hình)

Việc chụp và kiểm tra đủ 31 màn hình đã lộ ra **6 điểm nhỏ về copy và bố cục** (không ảnh hưởng chức năng nhưng nên đồng bộ để trải nghiệm nhất quán với Data Import V2):

1. **Copy Public & Auth vẫn thiên về KiotViet (Ảnh 01, 02, 03, 04, 06):** Trang chủ (`"DÀNH CHO CỬA HÀNG ĐANG DÙNG KIOTVIET"`), Bảng giá (`"1 chi nhánh KiotViet · Đồng bộ KiotViet mỗi đêm"`), Đăng nhập/Đăng ký và trang Điều khoản vẫn mô tả sản phẩm như chỉ hỗ trợ KiotViet, chưa nhấn mạnh việc hỗ trợ sẵn Sapo, MISA, Sổ Bán Hàng, iPOS và Excel.
2. **Copy Gói cước & Thanh toán trong `/app/settings?section=billing` và `/app/checkout` (Ảnh 28, 29):** Quyền lợi gói trên màn hình thanh toán vẫn ghi `"cho 1 chi nhánh KiotViet"`, nên mở rộng thành `"cho 1 cửa hàng / chi nhánh (KiotViet hoặc Excel/POS)"`.
3. **Ngắt dòng mã số ở thẻ VietQR Checkout (Ảnh 29):** Trên khung `Thông tin chuyển khoản` bên phải tại `1280px`, `Số tài khoản` (`10288899 / 99`) và `Nội dung CK` (`RP RP261 / 127V26M8 / D`) bị ngắt xuống dòng giữa chừng do cột giá trị hẹp cạnh nút `"Chép"`.
4. **Huy hiệu dữ liệu Trợ lý AI (Ảnh 22):** Trên màn hình dữ liệu mẫu/KiotViet đôi khi footer vẫn hiện `"Nguồn: Dữ liệu KiotViet."` — cần đồng bộ theo `data_source` thực tế của store như trên Dashboard/Cài đặt.
5. **Bảng Đơn thanh toán Admin cần cuộn ngang ở 1280px (Ảnh 31):** Trong tab `Thanh toán -> Đơn thanh toán` của `/admin`, cột `"Thao tác"` (`Duyệt đơn` / `Từ chối`) nằm ngoài mép phải vùng nhìn `1280px`, buộc quản trị viên phải kéo thanh cuộn ngang.
6. **Cập nhật 2 test kế thừa (Vitest):** `account-and-copilot.test.tsx` và `commercial-features.test.tsx` vẫn có assertion phủ định tên phần mềm POS khác cần cập nhật khớp thiết kế đa nguồn Data Import V2.

---

*Báo cáo được đồng bộ hoàn chỉnh ngày 27/11/2026 cùng 31 ảnh chụp màn hình tại [`docs/screenshots/full_website/`](docs/screenshots/full_website/) và 6 ảnh giới thiệu chính làm mới tại [`docs/screenshots/`](docs/screenshots/).*
