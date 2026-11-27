# Báo cáo Hiện trạng Toàn diện Website RetailPilot AI

> **Ngày đồng bộ báo cáo:** 27/11/2026 (cập nhật sau **Product Simplification Phases 1–3**)  
> **Phạm vi:** Toàn bộ website **RetailPilot AI** (Cổng công khai & Xác thực, Onboarding trung lập & Data Import V2, 3 màn hình nghiệp vụ cốt lõi `Dự báo · Nhập hàng · Hàng hóa` + Ngăn kéo `Trợ lý AI`, `Cài đặt` 7 mục & Thanh toán VietQR, và Admin Portal)  
> **Codebase tham chiếu:** Nhánh `dev` (`a323735` — Product Simplification Phases 1–3 · `c02996a` — Data Import V2 · Production live: `https://retailpilot.tutorhub.id.vn` / EC2 `16.179.1.156` · Bundle `index--1m2-auM.js`)  
> **Minh họa trực quan:** **32 ảnh chụp màn hình thực tế** (`1280x840`, zero console/5xx error trong phiên kiểm thử QA cục bộ trên bản build production)

---

## Mục lục

1. [Tóm tắt điều hành & Tiến trình nâng cấp (Data Import V2 -> Product Simplification)](#1-tóm-tắt-điều-hành--tiến-trình-nâng-cấp-data-import-v2---product-simplification)
2. [Kiến trúc hệ thống & Quy mô kỹ thuật hiện tại](#2-kiến-trúc-hệ-thống--quy-mô-kỹ-thuật-hiện-tại)
3. [Ma trận 17 trang React & Phân hệ nghiệp vụ](#3-ma-trận-17-trang-react--phân-hệ-nghiệp-vụ)
4. [Hành trình Toàn bộ Website qua 32 Màn hình Thực tế](#4-hành-trình-toàn-bộ-website-qua-32-màn-hình-thực-tế)
   - [Phần A: Cổng Công khai, Xác thực & Trung tâm Hỗ trợ (Ảnh 01–06)](#phần-a-cổng-công-khai-xác-thực--trung-tâm-hỗ-trợ-ảnh-0106)
   - [Phần B: Onboarding Trung lập & Data Import V2 (Ảnh 07–14)](#phần-b-onboarding-trung-lập--data-import-v2-ảnh-0714)
   - [Phần C: 3 Màn hình Nghiệp vụ Cốt lõi & Ngăn kéo Trợ lý AI (Ảnh 15–22)](#phần-c-3-màn-hình-nghiệp-vụ-cốt-lõi--ngăn-kéo-trợ-lý-ai-ảnh-1522)
   - [Phần D: Cài đặt 7 mục, Thanh toán VietQR & Admin Portal (Ảnh 23–31)](#phần-d-cài-đặt-7-mục-thanh-toán-vietqr--admin-portal-ảnh-2331)
5. [Độ tin cậy Kỹ thuật, Kiểm thử & Trạng thái Production](#5-độ-tin-cậy-kỹ-thuật-kiểm-thử--trạng-thái-production)
6. [Tổng kết các điểm UX/UI đã xử lý & Điểm tinh chỉnh nhỏ tiếp theo](#6-tổng-kết-các-điểm-uxui-đã-xử-lý--điểm-tinh-chỉnh-nhỏ-tiếp-theo)

---

## 1. Tóm tắt điều hành & Tiến trình nâng cấp (Data Import V2 -> Product Simplification)

Sau khi hoàn thiện **Data Import V2** (hỗ trợ song song **KiotViet API** và **Excel/CSV từ Sapo, MISA eShop, Sổ Bán Hàng, iPOS**), **RetailPilot AI** tiếp tục hoàn tất trọn bộ **Product Simplification (Phases 1–3, commit `a323735`)** theo nguyên tắc **"Simple Product, Powerful Engine"**: giữ nguyên toàn bộ **Forecast Engine + Budget Optimizer + AI Copilot**, đồng thời tái định vị toàn bộ trải nghiệm người dùng thành **trợ lý dự báo bán hàng và hỗ trợ quyết định nhập hàng** trả lời đúng 4 câu hỏi của chủ tiệm.

| Trục nâng cấp | Trước đây (25/11) | Sau Data Import V2 (`c02996a`) | Hiện tại — Product Simplification (`a323735`) |
|---|---|---|---|
| **Định vị sản phẩm & Copy công khai** | Phần mềm hỗ trợ KiotViet | Bổ sung nhập Excel nhưng trang công khai vẫn KiotViet-first | **Định vị thống nhất & đa nguồn:** Trả lời 4 câu hỏi cốt lõi trên Landing, Pricing, Auth, Checkout, Help & Pháp lý |
| **Điều hướng chính sau đăng nhập** | 5 tab (`Tổng quan`, `Nhập hàng`, `Hàng hóa`, `Trợ lý AI`, `Cài đặt`) | 5 tab | **Đúng 3 tab nghiệp vụ** (`Dự báo`, `Nhập hàng`, `Hàng hóa`); `Cài đặt` chuyển vào menu Tài khoản; nút nổi **`Hỏi trợ lý AI`** toàn cục |
| **Trợ lý AI Copilot** | Trang riêng `/app/assistant`, hiện tool steps nội bộ | Trang riêng, chân trang có chỗ vẫn ghi `KiotViet` | **Ngăn kéo trượt (`CopilotDrawer`)** theo ngữ cảnh trang/sản phẩm, ẩn bước kỹ thuật nội bộ, nguồn dữ liệu động |
| **Màn hình cốt lõi (`Dự báo`, `Nhập hàng`, `Hàng hóa`)** | Nhiều KPI/bộ lọc/preset kỹ thuật xuất hiện cùng lúc | Thêm cảnh báo dữ liệu cũ & Readiness | **Bố cục đọc nhanh 5 giây**, nhập vốn trực diện (`3tr / 5tr / 10tr`), Progressive Disclosure ẩn mục phụ, hành động theo trạng thái từng SKU |
| **Trải nghiệm lần đầu & Cài đặt** | Banner mẫu 3 nút dễ tràn mobile; Cài đặt 5 mục dài | Màn hình trống trung lập | **Checklist 4 bước tương tác**, banner mẫu 1 CTA gọn gàng (không tràn 390px), **Cài đặt 7 mục** rõ ràng, khung `VietQR` không gãy mã |

---

## 2. Kiến trúc hệ thống & Quy mô kỹ thuật hiện tại

Số liệu kiểm đếm trực tiếp từ mã nguồn nhánh `dev` (sau commit `a323735`):

- **Backend API (`api/`):**
  - **14 routers (`api/routers/`):** `admin.py`, `admin_ops.py`, `admin_platform.py`, `auth.py`, `billing.py`, `copilot.py`, `dashboard.py`, `datasets.py`, `notifications.py`, `orders.py`, `pos_sync.py`, `store.py`, `support.py`, `webhooks.py`.
  - **151 HTTP operations / 134 unique OpenAPI paths**, phân bổ theo nhóm: `admin (45)`, `auth (18)`, `copilot (18)`, `orders (15)`, `datasets (13)`, `billing (8)`, `store (7)`, `pos-sync (6)`, `subscription (4)`, `support (4)`, `notifications (3)`, `system (3)`, `dashboard (2)`, `forecast (1)`, `health (1)`, `inventory (1)`, `pricing (1)`, `webhooks (1)`.
  - **32 service modules (`api/services/`):** Gồm `dataset_import_service.py`, `dataset_merge_service.py`, `template_builder.py`, `pii_audit_service.py`, `pos_adapters.py`, `pos_scheduler.py`, `pos_sync_service.py`, `engine_adapter.py`, `copilot_agent.py`, `copilot_tools.py`, `copilot_masking.py`, `vietqr_service.py`, `morning_digest_service.py`, `pdf_export.py`, `receipt_pdf.py`, v.v.
- **Database (`api/models.py` — 33 bảng ORM):**
  - Cốt lõi cửa hàng & dữ liệu: `users`, `stores`, `store_sku_overrides`, `dataset_uploads`, `dataset_preview_sessions`, `dataset_audit_logs`, `analysis_snapshots`, `purchase_orders`, `pos_connections`.
  - AI Copilot & cá nhân hóa: `chat_sessions`, `chat_messages`, `store_memories`, `copilot_action_proposals`, `copilot_audit_logs`.
  - Thương mại, bảo mật & vận hành Admin: `subscriptions`, `subscription_plans`, `payment_orders`, `payment_transactions`, `refund_requests`, `trial_claims`, `user_sessions`, `email_verification_codes`, `password_reset_tokens`, `email_logs`, `security_audit_logs`, `rate_limit_buckets`, `support_tickets`, `support_ticket_messages`, `notifications`, `system_announcements`, `feature_flags`, `system_heartbeats`, `admin_audit_logs`.
- **Frontend (`web/src/`):** **17 trang React (`pages/*.tsx`, đã dọn `ForecastPage.tsx` dư thừa)** và **58 UI components (`components/**/*.tsx`)**, build Vite (`2.146 modules`, bundle `index--1m2-auM.js`).
- **Bộ kiểm thử tự động:** **10 file test Core/ML** (`tests/test_*.py`), **24 file test Backend API** (`tests_api/test_*.py`), và **20 file test Frontend** (`web/src/__tests__/*.test.tsx`, bổ sung `phase1-product-simplification.test.tsx`).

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
        AI["AI Copilot (Ngữ cảnh trang + Ẩn giá vốn)"]
    end

    subgraph App["4. Giao diện Đơn giản hóa (3 Tab + Drawer)"]
        UI["Dự báo · Nhập hàng · Hàng hóa"]
        DR["Ngăn kéo nổi Trợ lý AI"]
        BI["Cài đặt 7 mục · VietQR · Admin Portal"]
    end

    KV --> DM
    XL --> WZ --> RV --> DM
    DM --> FE --> OP
    DM --> AI
    OP --> UI
    AI --> DR
    FE --> BI
```

---

## 3. Ma trận 17 trang React & Phân hệ nghiệp vụ

| Phân hệ | Routes chính | File Trang (`web/src/pages/`) | Mục đích & Trạng thái sau Product Simplification |
|---|---|---|---|
| **Công khai & Thương mại** | `/`, `/pricing` | `LandingPage.tsx`, `PricingPage.tsx` | Định vị Trợ lý dự báo & nhập hàng (4 câu hỏi cốt lõi), mô phỏng vốn, bảng giá 3 gói đa nguồn POS |
| **Xác thực & Tài khoản** | `/login`, `/register`, `/verify-email`, `/forgot-password`, `/reset-password` | `AuthPage.tsx`, `VerifyEmailPage.tsx`, `ForgotPasswordPage.tsx`, `ResetPasswordPage.tsx` | Đăng ký/đăng nhập session bảo mật, copy trung lập KiotViet & Excel/CSV, chính sách mật khẩu chặt |
| **Hỗ trợ & Pháp lý** | `/help`, `/terms`, `/privacy`, `/refund-policy` | `HelpCenterPage.tsx`, `LegalPage.tsx` | Tìm kiếm FAQ đa nguồn dữ liệu (thêm hướng dẫn Excel/CSV), điều khoản & chính sách đồng bộ tên màn hình mới |
| **Onboarding & Data Import V2** | `/app/connect` | `ConnectKiotVietPage.tsx` | Chọn nguồn trung lập (KiotViet API <-> Import Wizard 3 bước Excel/CSV), nằm gọn trong shell 3 tab |
| **3 Màn hình Nghiệp vụ Cốt lõi** | `/app`, `/app/orders`, `/app/products` (+ `/app/assistant` legacy) | `HomePage.tsx`, `OrdersPage.tsx`, `InventoryPage.tsx`, `CopilotPage.tsx` | `Dự báo` đọc nhanh 5s + Checklist 4 bước; `Nhập hàng` nhập vốn trực diện; `Hàng hóa` 4 thẻ lọc + hành động theo trạng thái; `CopilotDrawer` nổi mọi trang |
| **Cài đặt 7 mục & Thanh toán** | `/app/settings`, `/app/checkout`, `/app/payment/result` | `AccountPage.tsx`, `CheckoutPage.tsx`, `PaymentResultPage.tsx` | 7 mục (`Dữ liệu cửa hàng`, `Cửa hàng`, `Thông báo`, `Trợ lý AI`, `Tài khoản & bảo mật`, `Gói dịch vụ`, `Trợ giúp`); VietQR không gãy mã |
| **Quản trị Hệ thống (Admin)** | `/admin` | `AdminPage.tsx` | 10 tab điều hành nền tảng (giữ nguyên toàn bộ nghiệp vụ quản trị) |

---

## 4. Hành trình Toàn bộ Website qua 32 Màn hình Thực tế

25 ảnh trọng tâm (01–09, 15–29 kèm 25b) vừa được chụp mới trực tiếp trên bản build production `a323735` chạy cục bộ (`1280x840`, **0 console error, 0 HTTP 5xx**); 7 ảnh luồng Import chi tiết (10–14) và Admin Portal (30–31) giữ nguyên từ cùng ngày 27/11/2026 do không đổi giao diện.

---

### Phần A: Cổng Công khai, Xác thực & Trung tâm Hỗ trợ (Ảnh 01–06)

#### 01. Trang chủ (`/` — Định vị mới & Mô phỏng vốn nhập hàng)
![Landing Page](docs/screenshots/full_website/01_landing_page.png)
- **Định vị sản phẩm rõ ràng ngay màn hình đầu tiên:** Tiêu đề phụ **`TRỢ LÝ DỰ BÁO BÁN HÀNG & QUYẾT ĐỊNH NHẬP HÀNG`**, nhấn mạnh dùng được với **KiotViet, Sapo, MISA eShop, Sổ Bán Hàng, iPOS hoặc tệp Excel có sẵn**, đi kèm widget mô phỏng gợi ý nhập hàng theo 3 mức vốn (`3,5 triệu`, `5 triệu`, `8 triệu`) và khối 4 câu hỏi cốt lõi ngay phía dưới.

#### 02. Trang Bảng giá (`/pricing`)
![Pricing Page](docs/screenshots/full_website/02_pricing_page.png)
- Ba gói minh bạch đã trung lập hóa hoàn toàn nguồn dữ liệu (`1 cửa hàng — hỗ trợ KiotViet & tệp Excel / CSV`): **Dùng thử** (`0đ / 14 ngày`), **Gói tháng** (`199.000đ / tháng`), và **Gói năm** (`1.990.000đ / năm`, tiết kiệm `17%`), kèm mục FAQ đồng bộ đường dẫn `Cài đặt → Gói dịch vụ`.

#### 03. Đăng nhập (`/login`)
![Auth Login](docs/screenshots/full_website/03_auth_login.png)
- Form đăng nhập gọn với câu dẫn trung lập (`"Đăng nhập để xem dự báo bán hàng và lên đơn nhập hàng theo vốn."`), hiện/ẩn mật khẩu và liên kết `Quên mật khẩu?`.

#### 04. Đăng ký tài khoản (`/register`)
![Auth Register](docs/screenshots/full_website/04_auth_register.png)
- Copy đăng ký nhấn mạnh dùng thử miễn phí 14 ngày hỗ trợ cả KiotViet lẫn tệp Excel / CSV, gắn hộp thoại Điều khoản sử dụng và Chính sách quyền riêng tư đồng bộ mới.

#### 05. Trung tâm Trợ giúp (`/help`)
![Help Center](docs/screenshots/full_website/05_help_center.png)
- Nhóm đầu tiên đổi thành **`Dữ liệu cửa hàng`** bổ sung bài hướng dẫn nhập Excel/CSV từ Sapo, MISA eShop, Sổ Bán Hàng, iPOS bên cạnh hướng dẫn KiotViet 4 bước, hướng dẫn nhập vốn mới và chính sách VietQR/hoàn tiền 14 ngày.

#### 06. Trang Pháp lý & Điều khoản (`/terms`, `/privacy`, `/refund-policy`)
![Legal Terms](docs/screenshots/full_website/06_legal_terms.png)
- Hợp nhất 3 tài liệu pháp lý chuẩn hóa theo định vị đa nguồn dữ liệu và cập nhật chính xác đường dẫn sang 7 mục `Cài đặt` mới (`Cài đặt → Trợ lý AI`, `Gói dịch vụ`, `Tài khoản & bảo mật`, `Trợ giúp`).

---

### Phần B: Onboarding Trung lập & Data Import V2 (Ảnh 07–14)

#### 07. Trạng thái chưa có dữ liệu trung lập (`/app` — Neutral Empty State trong Shell 3 tab)
![Empty State Neutral](docs/screenshots/full_website/07_empty_state_neutral.png)
- Thanh điều hướng mới chỉ còn 3 tab (`Dự báo`, `Nhập hàng`, `Hàng hóa`), hiển thị 2 lựa chọn ngang hàng: **Tôi sử dụng KiotViet** (`Kết nối KiotViet`) và **Tôi dùng phần mềm khác hoặc Excel** (`Tải dữ liệu bán hàng`), cùng lối tắt `"Dùng thử ->"` cửa hàng mẫu.

#### 08. Onboarding — Tab Kết nối tự động KiotViet (`/app/connect`)
![Connect KiotViet Tab](docs/screenshots/full_website/08_connect_kiotviet_tab.png)
- Luồng 3 bước cho chủ tiệm KiotViet (`1. Kết nối gian hàng -> 2. Chọn chi nhánh -> 3. Đồng bộ dữ liệu`) đặt trong shell 3 tab gọn gàng, kèm nút `"Xem thử dữ liệu mẫu ngay"`.

#### 09. Import Wizard Bước 1 — Chọn nguồn dữ liệu (`/app/connect?tab=upload`)
![Wizard Step 1 Source](docs/screenshots/full_website/09_wizard_step1_source.png)
- 6 lựa chọn nguồn file (`KiotViet`, `Sapo`, `MISA eShop`, `Sổ Bán Hàng`, `iPOS`, `Excel / Phần mềm khác`) để kích hoạt từ điển tự nhận diện tên cột tương ứng.

#### 10. Import Wizard Bước 2 — Xem trước cấu trúc & Bộ 3 file mẫu đồng bộ
![Wizard Step 2 Templates](docs/screenshots/full_website/10_wizard_step2_templates.png)
- Cho phép xem trước bảng cột chuẩn ngay trên giao diện và tải lẻ từng file `.xlsx` hoặc tải gói `3 file mẫu (.zip)` có **mã SKU khớp chéo giữa các file**.

#### 11. Import Wizard Bước 2 — Khớp cột tự động & Tham số chi nhánh
![Wizard Step 2 Files Matched](docs/screenshots/full_website/11_wizard_step2_files_matched.png)
- Tự nhận diện chuẩn số cột, giữ nút `"Chỉnh ghép cột"` thủ công cho từng file, và cho phép nhập `Tên chi nhánh` cùng `Ngày chốt tồn kho`.

#### 12. Import Wizard Bước 3 — Kiểm tra trước khi cập nhật (`Import Review`)
![Wizard Step 3 Import Review](docs/screenshots/full_website/12_wizard_step3_import_review.png)
- Thực thi `POST /datasets/preview`: tóm tắt trước khi lưu (`6 mặt hàng`, `24 hóa đơn mới`, `0 dòng đã có`, `4 ngày lịch sử`), gắn nhãn trung thực độ sẵn sàng dự báo và cho phép `"Tải báo cáo kiểm tra"` trước khi bấm `"Xác nhận cập nhật"`.

#### 13. Cập nhật định kỳ — Chọn phạm vi & Quy tắc gộp hóa đơn
![Incremental Scope Step 1](docs/screenshots/full_website/13_incremental_scope_step1.png)
- Hỗ trợ 4 phạm vi (`Trọn bộ`, `Chỉ cập nhật tồn kho hôm nay`, `Chỉ thêm hóa đơn mới`, `Chỉ cập nhật điều kiện nhập`), mặc định **`Gộp vào lịch sử hiện tại (Khuyên dùng)`**.

#### 14. Cập nhật định kỳ — Khử trùng tự động khi file bị chồng ngày
![Incremental Dedup Review](docs/screenshots/full_website/14_incremental_dedup_review.png)
- Tự động lọc trùng chính xác **`12 dòng dữ liệu đã được nhập trước đó`** và chỉ ghi nhận **`6 hóa đơn mới`**, nâng chuỗi lịch sử sạch từ `4 ngày` lên `5 ngày`.

---

### Phần C: 3 Màn hình Nghiệp vụ Cốt lõi & Ngăn kéo Trợ lý AI (Ảnh 15–22)

#### 15. Màn hình 01 — `Dự báo bán hàng` (`/app` — Bố cục đọc nhanh 5 giây)
![Dashboard Overview Full](docs/screenshots/full_website/15_dashboard_overview_full.png)
- **Đơn giản hóa triệt để theo Wireframe 4.2:** Thanh trên chỉ gồm 3 tab (`Dự báo`, `Nhập hàng`, `Hàng hóa`) + banner cửa hàng mẫu gọn 1 nút chính (`Thêm dữ liệu →` + `Thoát xem thử`).
- Card chính làm nổi bật **Doanh thu dự kiến 7 ngày tới (`11.791.689đ`)**, mức so sánh với trung bình 3 tháng, doanh thu nếu chỉ bán tồn hiện tại (`6,8 triệu`), biểu đồ 3 cột gọn (`9,32tr -> 10,2tr -> 11,79tr`), nút `"Xem cách tính"` và liên kết `"Xem nhu cầu từng mặt hàng →"`.
- Ngay dưới là đúng 2 card rủi ro (**Sắp hết hàng: `5 mặt hàng`**, **Hàng tồn nhiều: `10,7 triệu`**), khối **"Việc bạn nên làm hôm nay"**, nút nổi **`Hỏi trợ lý AI`** ở góc phải dưới, và `ImpactReportCard` thu gọn mặc định theo Progressive Disclosure.

#### 16. Modal Minh bạch Phương pháp Dự báo (`Xem cách tính`)
![Forecast Readiness Modal](docs/screenshots/full_website/16_forecast_readiness_modal.png)
- Mở trực tiếp từ nút `"Xem cách tính"` dưới biểu đồ doanh thu: giải thích rõ nguồn dữ liệu, số tháng lịch sử, mức độ tin cậy dự báo và sự khác biệt giữa doanh thu tiềm năng với doanh thu nếu chỉ bán lượng tồn hiện có.

#### 17. Checklist 4 bước làm quen & Cảnh báo Tồn kho đã cũ (`/app` — Dữ liệu Sapo cũ 6 ngày)
![Dashboard Stale Alert](docs/screenshots/full_website/17_dashboard_stale_alert.png)
- Hiển thị **Checklist 4 bước tương tác (`Bắt đầu nhanh · 2/4`)** với thanh tiến độ, đánh dấu hoàn thành 2 bước đầu, làm nổi bật bước 3 (`Lên đơn nhập →`) và bước 4 (`Hỏi Trợ lý AI` mở thẳng drawer).
- Bên dưới là banner cảnh báo dữ liệu cũ màu đỏ gọn gàng (`"Dữ liệu đã 6 ngày chưa được cập nhật..."` + `"Cập nhật tồn kho →"`) cùng nhãn trạng thái trung thực `Chưa đủ lịch sử bán hàng` trên card dự báo (`3.624.185đ`).

#### 18. Màn hình 02 — `Nhập hàng` theo câu hỏi vốn trực diện (`/app/orders`)
![Orders Create Plan](docs/screenshots/full_website/18_orders_create_plan.png)
- **Thay 3 preset kỹ thuật bằng câu hỏi trực diện theo Wireframe 5.1:** `"Bạn muốn nhập hàng với bao nhiêu vốn?"` kèm ô nhập tiền (`6.000.000 đ` tự ghi nhớ lần gần nhất), 3 nút chọn nhanh (`3 triệu`, `5 triệu`, `10 triệu`), chọn khung `7 / 14 / 30 ngày`, nút chính **`Gợi ý hàng cần nhập →`** và nút phụ **`So sánh với phương án khác`**.
- **Progressive Disclosure:** Mặc định chỉ hiện **`Danh sách hàng cần nhập (5 mặt hàng được đề xuất)`** kèm lý do ngắn + nút `"Tại sao?"`; 7 mặt hàng còn lại và bộ lọc mở rộng được gom gọn vào nút `"Tìm & xem thêm mặt hàng khác (7)"`.

#### 19. Lịch sử Đơn nhập & Tách phiếu theo Nhà cung cấp (`/app/orders?tab=history`)
![Orders History PO](docs/screenshots/full_website/19_orders_history_po.png)
- Hiển thị đơn đã chốt `PO-00001` (`1.932.000đ`, `3 nhà cung cấp · 3 mặt hàng`) nằm trong shell 3 tab thống nhất, hỗ trợ đánh dấu đã nhận hàng, tải Excel/PDF, sao chép gửi Zalo hoặc đẩy phiếu tạm KiotViet.

#### 20. Màn hình 03 — `Hàng hóa` với 4 thẻ lọc & hành động theo trạng thái (`/app/products`)
![Products Inventory](docs/screenshots/full_website/20_products_inventory.png)
- Dải lọc mặc định rút gọn còn đúng **4 thẻ** (`Tất cả 12`, `Sắp hết 5`, `Tồn nhiều 2`, `Ổn định 5`; thẻ `Hàng đang về` chỉ xuất hiện khi có đơn đang về), tiêu đề cột đổi thành **`Đang về`**, và nút hành động theo đúng trạng thái từng dòng (`Nhập thêm` cho hàng sắp hết, `Xử lý hàng tồn` cho hàng tồn nhiều, `Chi tiết` cho hàng ổn định).

#### 21. Ngăn kéo Chi tiết SKU & Công cụ Tính giá Xả hàng (`ProductDetailDrawer`)
![Product Detail Drawer](docs/screenshots/full_website/21_product_detail_drawer.png)
- Bấm `"Xử lý hàng tồn"` trên `Bia Tiger thùng 24 lon 330ml` (`POS-BI01`, tồn `28 Thùng`, đủ bán `~65,3 ngày`, vốn tồn `9,1 triệu`) mở ngay ngăn kéo chi tiết với công cụ **Tính giá xả hàng** (`-10%`, giá bán mới, lãi gộp còn lại và ngưỡng hòa vốn gộp tối đa).

#### 22. Ngăn kéo nổi `Trợ lý AI` theo ngữ cảnh (`CopilotDrawer`)
![AI Assistant](docs/screenshots/full_website/22_ai_assistant.png)
- Mở trực tiếp từ nút nổi **`Hỏi trợ lý AI`** ở mọi màn hình mà không làm mất trang đang xem: gắn sẵn chip ngữ cảnh (`Chi nhánh trung tâm`, `7 ngày`, `6.000.000đ`, `Ẩn giá vốn: Tắt`), 4 gợi ý câu hỏi theo đúng màn hình `Dự báo`, và dòng nguồn dữ liệu động **`Nguồn dữ liệu: Cửa hàng mẫu · Chi nhánh trung tâm`** (đã bỏ hoàn toàn dòng chữ cứng `KiotViet` và trùng lặp disclaimer).

---

### Phần D: Cài đặt 7 mục, Thanh toán VietQR & Admin Portal (Ảnh 23–31)

#### 23. Cài đặt 7 mục — `Dữ liệu cửa hàng` (`/app/settings?section=kiotviet`)
![Settings Data Source Stale](docs/screenshots/full_website/23_settings_datasource_stale.png)
- Thanh menu bên trái tổ chức lại thành đúng **7 mục rõ ràng** chia 2 nhóm (`CỬA HÀNG & DỮ LIỆU`: `Dữ liệu cửa hàng`, `Cửa hàng`, `Thông báo`, `Trợ lý AI`; `TÀI KHOẢN & HỖ TRỢ`: `Tài khoản & bảo mật`, `Gói dịch vụ`, `Trợ giúp`), đồng bộ 100% với menu thả xuống Tài khoản trên header.
- Phần lịch sử phiên bản & chẩn đoán kỹ thuật được thu gọn mặc định phía dưới, giữ giao diện sạch để chủ tiệm tập trung cập nhật dữ liệu mới.

#### 24. Mở rộng Lịch sử Phiên bản Dữ liệu & Khôi phục (`/app/settings?section=kiotviet`)
![Settings Version Rollback](docs/screenshots/full_website/24_settings_version_rollback.png)
- Khi bấm mở mục `"Lịch sử phiên bản, khôi phục & chất lượng dữ liệu"`, chủ tiệm vẫn xem đủ từng phiên bản dataset (`#1 Sapo Trọn bộ`, `#2 Sapo Chỉ cập nhật hóa đơn · Đang sử dụng`), tải báo cáo lỗi hoặc khôi phục nguyên tử về phiên bản trước.

#### 25a. Cài đặt `Cửa hàng` & Ngân sách Mặc định (`/app/settings?section=store`)
![Settings Store](docs/screenshots/full_website/25_settings_store_digest.png)
- Quản lý tên cửa hàng, loại hình kinh doanh, ngân sách nhập mặc định (`6.000.000 VNĐ`) và khung kế hoạch (`7 / 14 / 30 ngày`); tùy chọn kỹ thuật `Mức dự phòng sức bán` được đưa vào mục mở rộng nâng cao.

#### 25b. Cài đặt `Thông báo` & Bản tin Buổi sáng (`/app/settings?section=notifications`)
![Settings Notifications](docs/screenshots/full_website/25b_settings_notifications.png)
- Mục tách riêng chuyên quản lý **Bản tin nhập hàng buổi sáng** gửi email định kỳ lúc 07:00, kèm nút xem trước nội dung bản tin.

#### 26. Cài đặt `Trợ lý AI` & Bảo mật Giá vốn (`/app/settings?section=ai`)
![Settings AI Security](docs/screenshots/full_website/26_settings_ai_security.png)
- Chuyển đổi `Chế độ cơ bản` / `Trợ lý AI thông minh`, bật/tắt `Ẩn giá vốn và số tiền`, quản lý `2/30 Quy tắc cửa hàng` và theo dõi hạn mức lượt hỏi AI.

#### 27. Cài đặt `Tài khoản & bảo mật` (`/app/settings?section=account`)
![Settings Account Security](docs/screenshots/full_website/27_settings_account_security.png)
- Cập nhật hồ sơ, trạng thái xác minh email, đổi mật khẩu, nhật ký bảo mật đăng nhập, quản lý thiết bị đang hoạt động và khu vực xóa tài khoản vĩnh viễn.

#### 28. Cài đặt `Gói dịch vụ` (`/app/settings?section=billing`)
![Settings Billing Support](docs/screenshots/full_website/28_settings_billing_support.png)
- Theo dõi kỳ dùng thử (`Còn 14 ngày`), đơn thanh toán VietQR đang mở, lịch sử thanh toán và yêu cầu hoàn tiền (mục gửi phiếu hỗ trợ đã tách gọn sang mục `Trợ giúp` ngay dưới trong sidebar).

#### 29. Cổng Thanh toán VietQR Tự động Đối soát (`/app/checkout`)
![Checkout VietQR](docs/screenshots/full_website/29_checkout_vietqr.png)
- Copy quyền lợi gói đã trung lập hóa (`cho 1 cửa hàng (KiotViet hoặc Excel / CSV)`), và khung **`Nội dung chuyển khoản`** hiển thị rõ trên một hàng duy nhất (`RP RP2611277DWGKS` + nút `Chép`), khắc phục hoàn toàn lỗi gãy dòng giữa chừng trước đây.

#### 30. Admin Portal — Tổng quan Vận hành & Doanh thu (`/admin`)
![Admin Overview](docs/screenshots/full_website/30_admin_overview.png)
- Bảng điều khiển `10 tab` quản trị nền tảng: KPI doanh thu thực (`MRR/ARR`), biểu đồ 6 tháng, hàng đợi `Cần xử lý` và danh sách khách hàng gần đây.

#### 31. Admin Portal — Quản lý Đơn Thanh toán VietQR (`/admin` -> `Thanh toán`)
![Admin Payments](docs/screenshots/full_website/31_admin_stores_payments.png)
- Tab `Thanh toán` với 3 phân mục (`Sổ giao dịch`, `Đơn thanh toán`, `Hoàn tiền`), bộ lọc tìm kiếm mã `RP...`/email và các chip trạng thái.

---

## 5. Độ tin cậy Kỹ thuật, Kiểm thử & Trạng thái Production

Kết quả xác minh thực tế cho bản **Product Simplification Phases 1–3 (`a323735`)**:

- **Frontend Typecheck & Production Build:**
  - `npm run typecheck` (`tsc --noEmit`): **exit code 0** (0 lỗi TypeScript).
  - `npm run build` (`vite build`): **exit code 0** (`2.146 modules`, build sạch `dist/assets/index--1m2-auM.js` và `dist/assets/index-BsZXiPCB.css` trên cả local lẫn Docker EC2).
- **Frontend Tests (Phase 1) & Backend Tests (Data Import V2):**
  - Bộ test Phase 1 + M1 + M3 + IA/Shell (`phase1-product-simplification.test.tsx` cùng các suite shell/core/copilot): **14/14 passed** sau Phase 1. (Phase 2 & 3 tập trung tối ưu giao diện và xác minh bằng `typecheck` + `build` + QA trình duyệt theo yêu cầu).
  - Backend API & Core (không thay đổi sau `c02996a`): **18/18 passed** ở bộ Data Import V2 và **5/5 passed** ở bộ preview/commit/rollback + PostgreSQL advisory lock.
- **Production Live (`https://retailpilot.tutorhub.id.vn` / EC2 `16.179.1.156`):**
  - Đã deploy commit `a323735` qua `deploy_to_ec2.ps1` (giữ nguyên PostgreSQL & `.env`), `retailpilot-app-1` và `retailpilot-db-1` đạt trạng thái **`healthy`**, log Uvicorn & `scheduler` sạch.
  - Xác minh HTTPS trực tiếp: `GET /`, `/pricing`, `/login`, `/register`, `/help`, `/terms` đều trả **HTTP 200** với bundle mới `index--1m2-auM.js`; `GET /api/v1/health` trả **HTTP 200 `{"status":"ok"}`**.
- **QA trình duyệt trên 25 ảnh chụp mới (`1280x840`):** **0 console error, 0 HTTP 5xx**.

---

## 6. Tổng kết các điểm UX/UI đã xử lý & Điểm tinh chỉnh nhỏ tiếp theo

### Các điểm tồn đọng từ báo cáo trước đã được giải quyết trong `a323735`
- **Đã xử lý — Copy Public, Auth, Pháp lý & Trợ giúp thiên về KiotViet:** Đã trung lập hóa toàn bộ `LandingPage`, `PricingPage`, `AuthPage`, `LegalPage`, `LegalModal`, `HelpCenterPage` và `PublicFooter` theo định vị đa nguồn POS & 4 câu hỏi cốt lõi.
- **Đã xử lý — Copy Gói cước & Thanh toán:** Đã chuyển toàn bộ mô tả sang `1 cửa hàng (KiotViet hoặc Excel / CSV)` trên cả `/pricing` và `/app/checkout`.
- **Đã xử lý — Gãy dòng mã số trên thẻ VietQR (Ảnh 29):** `Nội dung chuyển khoản` và `Số tài khoản` đã hiển thị trọn vẹn trên một dòng rõ ràng kèm nút `Chép`.
- **Đã xử lý — Nhãn nguồn dữ liệu trong Trợ lý AI (Ảnh 22):** Hiển thị động theo nguồn thực tế (`Cửa hàng mẫu · Chi nhánh trung tâm` / `Sapo (Excel / CSV)` / `KiotViet`).
- **Đã xử lý — Tràn ngang `DemoModeBanner` trên mobile `390px`:** Rút gọn thành 1 nút chính `Thêm dữ liệu →` + nút phụ `Thoát xem thử`.

### 3 điểm tinh chỉnh nhỏ phát hiện qua ảnh chụp mới (cho đợt polish tiếp theo)
1. **Lặp từ `"so với so với"` trên dòng biến động dự báo (Ảnh 15, 17):** Trong `HomePage.tsx`, dòng phụ dưới doanh thu hiển thị `"Tăng 15,7% so với so với trung bình 3 tháng gần nhất"` do cả tiền tố giao diện lẫn chuỗi `baselineLabel` đều có cụm `"so với"`.
2. **Sát mép tiêu đề chào mừng trong `CopilotDrawer` (Ảnh 22):** Ở chiều cao `840px`, dòng `"Bạn muốn kiểm tra điều gì hôm nay?"` nằm hơi sát mép dưới thanh chip ngữ cảnh của drawer; nên thêm một chút `pt-4` ở vùng cuộn chào mừng.
3. **Bảng Đơn thanh toán Admin cuộn ngang ở `1280px` (Ảnh 31):** Thuộc phạm vi Admin Portal (không nằm trong đợt đơn giản hóa khách hàng Phase 1–3), có thể tối ưu độ rộng cột sau khi kết thúc kiểm thử khách hàng Phase 4.

---

*Báo cáo tổng hợp đầy đủ 32 màn hình trên toàn bộ website RetailPilot AI — đồng bộ với commit `a323735` trên production ngày 27/11/2026.*
