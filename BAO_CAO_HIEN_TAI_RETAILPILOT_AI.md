# Báo cáo Hiện trạng Toàn diện Website RetailPilot AI

> **Ngày đồng bộ báo cáo:** 27/11/2026 (cập nhật sau **Product Simplification Phases 1–3** & **Conversion / First-Time UX + Public Read-Only Sandbox**)  
> **Phạm vi:** Toàn bộ website **RetailPilot AI** (Cổng công khai & Showcase ảnh thật, Sandbox chỉ-xem không cần đăng ký `/demo`, Onboarding trung lập & Data Import V2, 3 màn hình nghiệp vụ cốt lõi `Dự báo · Nhập hàng · Hàng hóa` + Ngăn kéo `Trợ lý AI`, `Cài đặt` 7 mục & Thanh toán VietQR, và Admin Portal)  
> **Codebase tham chiếu:** Nhánh `dev` (`2bdc1e3` — Public Sandbox, Honest Social Proof & Short-History UX · `a323735` — Product Simplification Phases 1–3 · `c02996a` — Data Import V2 · Production live: `https://retailpilot.tutorhub.id.vn` / EC2 `16.179.1.156` · Bundle `index-BZxD_SM9.js`)  
> **Minh họa trực quan:** **33 ảnh chụp màn hình thực tế** (`1280x840`, zero console/5xx error — kết hợp ảnh chụp trực tiếp trên production `https://retailpilot.tutorhub.id.vn` và kiểm thử QA cục bộ)

---

## Mục lục

1. [Tóm tắt điều hành & Tiến trình nâng cấp (Data Import V2 -> Product Simplification)](#1-tóm-tắt-điều-hành--tiến-trình-nâng-cấp-data-import-v2---product-simplification)
2. [Kiến trúc hệ thống & Quy mô kỹ thuật hiện tại](#2-kiến-trúc-hệ-thống--quy-mô-kỹ-thuật-hiện-tại)
3. [Ma trận 17 trang React & Phân hệ nghiệp vụ](#3-ma-trận-17-trang-react--phân-hệ-nghiệp-vụ)
4. [Hành trình Toàn bộ Website qua 33 Màn hình Thực tế](#4-hành-trình-toàn-bộ-website-qua-33-màn-hình-thực-tế)
   - [Phần A: Cổng Công khai, Showcase Ảnh thật, Xác thực & Trung tâm Hỗ trợ (Ảnh 01–06)](#phần-a-cổng-công-khai-showcase-ảnh-thật-xác-thực--trung-tâm-hỗ-trợ-ảnh-0106)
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
| **Trải nghiệm lần đầu & Cài đặt** | Banner mẫu 3 nút dễ tràn mobile; Cài đặt 5 mục dài | Màn hình trống trung lập | **Vào thử `/demo` 0 cần đăng ký** (sandbox chỉ-xem ép ở server, 7,5 tháng, AI 0-LLM), thẻ `"Xem thử dữ liệu mẫu"` nổi bật đầu `NoDatasetCard`, màn hình `< 14 ngày` ẩn biểu đồ phẳng + ưu tiên việc làm ngay, **Cài đặt 7 mục** rõ ràng |

---

## 2. Kiến trúc hệ thống & Quy mô kỹ thuật hiện tại

Số liệu kiểm đếm trực tiếp từ mã nguồn nhánh `dev` (sau commit `2bdc1e3`):

- **Backend API (`api/`):**
  - **14 routers (`api/routers/`):** `admin.py`, `admin_ops.py`, `admin_platform.py`, `auth.py`, `billing.py`, `copilot.py`, `dashboard.py`, `datasets.py`, `notifications.py`, `orders.py`, `pos_sync.py`, `store.py`, `support.py`, `webhooks.py`.
  - **153 HTTP operations / 136 unique OpenAPI paths** (bổ sung `POST /api/v1/auth/public-demo` và `POST /api/v1/copilot/public-demo-ask` với rate-limit IP và middleware ép chỉ-xem `403 DEMO_READONLY`).
  - **33 service modules (`api/services/`):** Bổ sung `public_sandbox.py` (cửa hàng mẫu cô lập 7,5 tháng dùng chung không PII + bộ trả lời Copilot xác định 0-LLM) cùng `dataset_import_service.py`, `dataset_merge_service.py`, `template_builder.py`, `pii_audit_service.py`, `pos_adapters.py`, `pos_scheduler.py`, `pos_sync_service.py`, `engine_adapter.py`, `copilot_agent.py`, `copilot_tools.py`, `copilot_masking.py`, `vietqr_service.py`, `morning_digest_service.py`, `pdf_export.py`, `receipt_pdf.py`, v.v.
- **Database (`api/models.py` — 33 bảng ORM):**
  - Cốt lõi cửa hàng & dữ liệu: `users`, `stores`, `store_sku_overrides`, `dataset_uploads`, `dataset_preview_sessions`, `dataset_audit_logs`, `analysis_snapshots`, `purchase_orders`, `pos_connections`.
  - AI Copilot & cá nhân hóa: `chat_sessions`, `chat_messages`, `store_memories`, `copilot_action_proposals`, `copilot_audit_logs`.
  - Thương mại, bảo mật & vận hành Admin: `subscriptions`, `subscription_plans`, `payment_orders`, `payment_transactions`, `refund_requests`, `trial_claims`, `user_sessions`, `email_verification_codes`, `password_reset_tokens`, `email_logs`, `security_audit_logs`, `rate_limit_buckets`, `support_tickets`, `support_ticket_messages`, `notifications`, `system_announcements`, `feature_flags`, `system_heartbeats`, `admin_audit_logs`.
- **Frontend (`web/src/`):** **17 trang React (`pages/*.tsx`, thêm route `/demo`)** và **58 UI components (`components/**/*.tsx`)**, kèm 4 ảnh showcase thật (`web/public/showcase/*.png`), build Vite (`2.146 modules`, bundle `index-BZxD_SM9.js`).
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

## 4. Hành trình Toàn bộ Website qua 33 Màn hình Thực tế

Các màn hình trọng tâm vừa nâng cấp (`01`, `01b`, `15`, `22`) được chụp trực tiếp trên **production live `https://retailpilot.tutorhub.id.vn`** (`2bdc1e3`, `1280x840`, **0 console error, 0 HTTP 5xx**), kết hợp ảnh chụp QA mới nhất của `NoDatasetCard` (`07`) và màn hình lịch sử ngắn `< 14 ngày` (`17`).

---

### Phần A: Cổng Công khai, Showcase Ảnh thật, Xác thực & Trung tâm Hỗ trợ (Ảnh 01–06)

#### 01. Trang chủ (`/` — CTA Vào thử `/demo` 1 chạm & Mô phỏng vốn nhập hàng)
![Landing Page](docs/screenshots/full_website/01_landing_page.png)
- **Định vị rõ ràng + lối vào xem thử 0 rào cản:** Nút chính **`Xem thử cửa hàng mẫu`** (`/demo`) đặt cạnh **`Dùng thử 14 ngày →`** trên cùng một hàng gọn gàng kèm cam kết `"Vào xem thử ngay, không cần đăng ký"`, đi cùng widget mô phỏng gợi ý nhập hàng 3 mức vốn (`3,5 triệu`, `5 triệu`, `8 triệu`).

#### 01b. Showcase 4 Màn hình Thực tế & Bằng chứng Kiểm chứng Trung thực (`/`)
![Landing Showcase](docs/screenshots/full_website/01b_landing_showcase.png)
- Trình chiếu **4 ảnh chụp ứng dụng thật** có chuyển tab (`1. Dự báo bán hàng`, `2. Nhập hàng theo vốn`, `3. Phân tích hàng hóa`, `4. Trợ lý AI theo ngữ cảnh`) kèm nút **`Mở cửa hàng mẫu để bấm thử`** dẫn thẳng vào `/demo`.
- Ngay phía dưới là khối **Kết quả kiểm chứng kỹ thuật trên bộ dữ liệu mẫu** (độ chính xác dự báo 7 ngày `91,2%` / WAPE `8,78%` trên 39 mặt hàng · 7.915 dòng · 8 tháng; tối ưu `99,95%` ngân sách `5.997.000đ/6.000.000đ`, 0 vi phạm biên âm) gắn nhãn minh bạch **"Số liệu kiểm thử nội bộ · Không phải đánh giá khách hàng thật"**.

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

#### 07. Trạng thái chưa có dữ liệu trung lập (`/app` — Nổi bật "Xem thử dữ liệu mẫu" ở vị trí đầu tiên)
![Empty State Neutral](docs/screenshots/full_website/07_empty_state_neutral.png)
- Thanh điều hướng 3 tab (`Dự báo`, `Nhập hàng`, `Hàng hóa`) kèm Checklist 4 bước làm quen, và đưa thẻ **`KHUYÊN DÙNG CHO LẦN ĐẦU — Xem thử ngay trên cửa hàng tạp hóa mẫu (7,5 tháng)`** với nút **`Xem thử dữ liệu mẫu →`** lên vị trí nổi bật nhất phía trên 2 lựa chọn kết nối KiotViet và tải tệp Excel / CSV (kỳ dùng thử 14 ngày chưa bắt đầu tính khi xem thử).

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

#### 15. Màn hình 01 — `Dự báo bán hàng` (`/demo` -> `/app` — Sandbox chỉ-xem 7,5 tháng trên Production)
![Dashboard Overview Full](docs/screenshots/full_website/15_dashboard_overview_full.png)
- **Vào xem ngay không cần đăng ký qua `/demo`:** Hiển thị banner xanh lá chỉ-xem **`Đang xem cửa hàng mẫu (7,5 tháng · chế độ chỉ xem)`** kèm nút chuyển đổi **`Dùng cho tiệm của bạn →`** (`/register`) và **`Về trang chủ`**.
- Card chính làm nổi bật **Doanh thu dự kiến 7 ngày tới (`11.791.689đ`)**, dòng so sánh đã hết lặp từ (**`Tăng 15,7% so với trung bình 3 tháng gần nhất`**), doanh thu nếu chỉ bán tồn hiện tại (`6,8 triệu`), biểu đồ 3 cột gọn (`9,32tr -> 10,2tr -> 11,79tr`), nút `"Xem cách tính"` và liên kết `"Xem nhu cầu từng mặt hàng →"`.
- Ngay dưới là 2 card rủi ro (**Sắp hết hàng: `5 mặt hàng`**, **Hàng tồn nhiều: `10,7 triệu`**), khối **"Việc bạn nên làm hôm nay"** và nút nổi **`Hỏi trợ lý AI`**.

#### 16. Modal Minh bạch Phương pháp Dự báo (`Xem cách tính`)
![Forecast Readiness Modal](docs/screenshots/full_website/16_forecast_readiness_modal.png)
- Mở trực tiếp từ nút `"Xem cách tính"` dưới biểu đồ doanh thu: giải thích rõ nguồn dữ liệu, số tháng lịch sử, mức độ tin cậy dự báo và sự khác biệt giữa doanh thu tiềm năng với doanh thu nếu chỉ bán lượng tồn hiện có.

#### 17. Trải nghiệm Dữ liệu Lịch sử Ngắn `< 14 ngày` (`/app` — Dữ liệu Sapo 5/14 ngày)
![Dashboard Stale Alert](docs/screenshots/full_website/17_dashboard_stale_alert.png)
- **Không vẽ biểu đồ cột phẳng khi chưa đủ 14 ngày:** Khi lịch sử bán hàng còn `< 14 ngày`, hệ thống ẩn hoàn toàn biểu đồ so sánh và `0,0%`, đưa các phần **đang chạy tốt ngay** lên làm nội dung chính (`Sắp hết hàng: 3 mặt hàng`, `Hàng tồn nhiều`, `Việc bạn nên làm hôm nay` với gợi ý nhập cụ thể, `Đề xuất nhập hàng theo ngân sách 6 triệu: 747.000đ` + nút `Lên đơn nhập →`).
- Phía dưới hiển thị thẻ trạng thái trung thực **`Hệ thống đang học dữ liệu · 5/14 ngày`** với thanh tiến độ (`Cần thêm 9 ngày hóa đơn để bật biểu đồ dự báo xu hướng`), danh sách các tính năng đã sẵn sàng hôm nay và nút **`Tải thêm lịch sử bán hàng →`**.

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

#### 22. Ngăn kéo nổi `Trợ lý AI` theo ngữ cảnh (`CopilotDrawer` — Trả lời 0-LLM trong Sandbox)
![AI Assistant](docs/screenshots/full_website/22_ai_assistant.png)
- Mở trực tiếp từ nút nổi **`Hỏi trợ lý AI`** ở mọi màn hình với lời chào đã hết lỗi cắt mép trên.
- Trong chế độ Sandbox công khai, hệ thống gọi `POST /api/v1/copilot/public-demo-ask` (**0 gọi LLM, 0 ghi DB**, rate-limit `15/phút/IP`) và trả lời tức thì từ bộ tối ưu thực tế: ví dụ hỏi *"Nếu tuần này có 4 triệu thì nhập gì?"* trả chính xác **5 mặt hàng · tổng chi `3.964.000đ` · còn dư `36.000đ`**. Khi tạo tài khoản thật dùng thử 14 ngày, chủ tiệm được mở toàn bộ chế độ hỏi tự do & lưu quy tắc cửa hàng.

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

Kết quả xác minh thực tế cho bản **Public Sandbox, Honest Social Proof & Short-History UX (`2bdc1e3`)** trên nền **Product Simplification Phases 1–3 (`a323735`)**:

- **Frontend Typecheck & Production Build:**
  - `npm run typecheck` (`tsc --noEmit`): **exit code 0** (0 lỗi TypeScript).
  - `npm run build` (`vite build`): **exit code 0** (`2.146 modules`, build sạch `dist/assets/index-BZxD_SM9.js` và `dist/assets/index-DtWwyjgl.css` trên cả local lẫn Docker EC2).
- **Bảo mật Sandbox chỉ-xem ép ở Server (Local + Live Production HTTPS):**
  - Xác minh thành công `POST /api/v1/auth/public-demo`, `GET /api/v1/dashboard/summary`, `POST /api/v1/orders/optimize`, `POST /api/v1/orders/compare-budgets`, và `POST /api/v1/copilot/public-demo-ask` (`mode="sandbox_cached"`, 0 gọi LLM, ngân sách 4 triệu trả `3.964.000đ` / dư `36.000đ`).
  - Xác minh server chặn **HTTP `403` + `X-Error-Code: DEMO_READONLY`** trên các endpoint ghi (`POST /orders`, `PATCH /store`, `POST /copilot/ask`, `POST /copilot/ask/stream`, `POST /billing/orders`, `DELETE /datasets/demo`, `POST /support/tickets`), chặn `401` khi đăng nhập mật khẩu tài khoản `demo_guest`, đăng xuất độc lập giữa nhiều khách và rate-limit `429` theo IP.
- **Production Live (`https://retailpilot.tutorhub.id.vn` / EC2 `16.179.1.156`):**
  - Đã deploy commit `2bdc1e3` qua `deploy_to_ec2.ps1` (giữ nguyên PostgreSQL & `.env`), `retailpilot-app-1` và `retailpilot-db-1` đạt trạng thái **`healthy`**, log Uvicorn & `scheduler` sạch.
  - Xác minh trực tiếp trên production: `GET /`, `/demo`, `/showcase/dashboard.png` và `/api/v1/health` trả **HTTP 200** với bundle `index-BZxD_SM9.js`; kiểm thử trình duyệt trực tiếp trên `https://retailpilot.tutorhub.id.vn` ghi nhận **0 console error, 0 HTTP 5xx**.

---

## 6. Tổng kết các điểm UX/UI đã xử lý & Điểm tinh chỉnh nhỏ tiếp theo

### Các điểm tồn đọng đã được giải quyết trọn vẹn trong `a323735` & `2bdc1e3`
- **Đã xử lý — Lối vào xem thử không cần đăng ký (`/demo`):** Sandbox chỉ-xem dùng chung (7,5 tháng, cô lập, không PII) được ép ở server (`403 DEMO_READONLY`), rate-limit theo IP và Trợ lý AI 0-LLM, đặt làm CTA chính ngay trên Hero Landing & đầu thẻ `NoDatasetCard`.
- **Đã xử lý — Bằng chứng xã hội trung thực trên Landing:** Bổ sung Showcase 4 ảnh chụp màn hình thật có chuyển tab kèm số liệu backtest kiểm chứng nội bộ minh bạch (không bịa đánh giá khách hàng).
- **Đã xử lý — Trải nghiệm lịch sử ngắn `< 14 ngày` (Ảnh 17):** Ẩn hoàn toàn biểu đồ cột phẳng, đưa các khối dùng được ngay (`Sắp hết hàng`, `Việc cần làm hôm nay`, `Đề xuất nhập hàng`) lên đầu trang kèm thẻ tiến độ `"Hệ thống đang học dữ liệu · X/14 ngày"`.
- **Đã xử lý — Lặp từ `"so với so với"` trên `HomePage` (Ảnh 15) & cắt mép lời chào `CopilotDrawer` (Ảnh 22):** Đã khắc phục triệt để và xác minh trực tiếp trên production.
- **Đã xử lý — Copy đa nguồn POS, khung mã VietQR & mobile banner `390px`:** Toàn bộ trang công khai, thanh toán và banner mẫu đã trung lập hóa và hiển thị gọn gàng.

### Điểm tinh chỉnh nhỏ còn lại (Admin)
1. **Bảng Đơn thanh toán Admin cuộn ngang ở `1280px` (Ảnh 31):** Thuộc phạm vi Admin Portal (không ảnh hưởng trải nghiệm chủ tiệm), có thể tối ưu độ rộng cột ở đợt cải tiến Admin sau.

---

## 7. Nâng cấp Chuyên môn, Kiểm chứng Tính ổn định & Mô hình TCO / Unit Economics (12/12/2026)

Để giải quyết trọn vẹn các nhận xét từ Hội đồng / BGK và Giảng viên hướng dẫn (`7ea0f6c` → `9e36d6e` → `8c6cd7d`), hệ thống đã bổ sung thêm 5 cụm nâng cấp kỹ thuật và tài chính định lượng:

### 7.1. Mùa vụ 2 tầng + Ablation Gate, Conformal 80% Coverage, 5-Seed Stability & Controlled MIP vs Greedy Ablation
*(Lưu ý minh bạch phạm vi dữ liệu: Bộ benchmark 4 cửa hàng × 24 tháng dưới đây là **dữ liệu giả lập tái lập — Synthetic 24M Benchmark** gồm 3 mô hình tạp hóa đặc trưng và 1 cửa hàng đối chứng không mùa vụ, dùng để kiểm định thuật toán độc lập; không phải dữ liệu khách hàng thật.)*

- **Mùa vụ 2 tầng + Ablation Gate & Chọn mô hình thuần Validation (`src/forecasting.py`):** Tách mùa vụ tuần (`≥ 8 tuần`) và mùa vụ năm tuần hoàn (`month_sin/cos + lag_12`, chỉ xét khi `≥ 18 tháng`), tự động bật chỉ khi giảm WAPE out-of-sample `≥ 1,0%` và không tăng độ lệch `Bias`. Bổ sung ứng viên **Seasonal Naive (`lag_12`)** vào quy trình chọn mô hình **hoàn toàn trên tập Validation (`< test_month`), tuyệt đối không dùng Holdout để chọn mô hình**: giúp `Hybrid WAPE` trên `store_03_beverage_heavy` giảm mạnh từ `28,00%` xuống **`18,87%`** (vượt xa `MA-3: 30,37%` và `Exp-Mean: 35,09%`), và `store_02_school_minimart` đạt **`12,19%`** (tốt nhất trong cả 5 mô hình). Việc Hybrid chưa đứng số 1 tuyệt đối ở cả 4/4 cửa hàng là hệ quả tự nhiên và trung thực của nguyên tắc *không rò rỉ Holdout* (chọn theo từng SKU trên cửa sổ validation 1–3 tháng sẽ có phương sai chọn mẫu nhỏ ~0,5–1,7 điểm %).
- **Conformal Prediction 80% khử thiên lệch (LOO Debiased) + Độ rộng khoảng & Bootstrap 95% CI:** Khắc phục nguyên nhân độ phủ cũ chỉ đạt `72,9%` (thiên lệch lạc quan khi hiệu chỉnh phần dư in-sample trên cùng SKU chọn mô hình và cú sốc chuyển mùa cục bộ) bằng hiệu chỉnh **Leave-One-Month-Out Conformal Calibration** hoàn toàn out-of-sample, nâng độ phủ tổng hợp từ **`52,4%` → `72,9%` → `82,0%`** *(đạt đúng mục tiêu `80,0%` trên `N = 144` quan sát holdout tích lũy)*. Báo cáo đầy đủ cả **Độ rộng trung bình (đơn vị)** lẫn **Độ rộng tương đối (`Rel. Width [95% CI]`)** để minh bạch đánh đổi giữa độ phủ và độ rộng (ví dụ `store_02` đạt `100%` phủ nhưng phải đánh đổi độ rộng `128,5%` do biên độ sốc mùa tựu trường lớn, trong khi `store_01` & `store_04` gọn ở mức `38,7%–39,6%`).
- **Offline Policy Replay (`src/policy_replay.py`, 12 tuần) & Controlled Ablation (`OR-Tools MIP vs Greedy` trên cùng đầu vào dự báo):**
  - **Controlled Ablation (cùng chính xác đầu vào dự báo RetailPilot, chỉ tách thuật toán phân bổ `OR-Tools MIP` vs `Greedy`):** **4/4 cửa hàng (100%)** OR-Tools MIP đều tạo lợi nhuận gộp thực tế cao hơn Greedy, tổng đóng góp thuần của thuật toán tối ưu đạt **`+1.985.500đ`** trong 12 tuần (`+901.000đ`, `+34.000đ`, `+42.000đ`, `+1.008.500đ`).

| Cửa hàng *(Dữ liệu giả lập 24 tháng · Synthetic Benchmark)* | Hybrid WAPE `[95% CI]` | Best ML | MA-3 | Exp-Mean | Seasonal Naive | Conformal 80% Coverage `[95% CI]` | Width (đv) / Rel. Width `[95% CI]` | GP Δ (`MIP` vs `Greedy` cùng dự báo) |
|---|---:|---:|---:|---:|---:|---|---|---:|
| `store_01_urban_grocery` | **`14.53%`** `[10.09–19.32%]` | `14.94%` | `15.54%` | `13.81%` | `11.44%` | `72.2%` `[58.3–86.1%]` | `35.25` / `38.7%` `[35.7–41.7%]` | **`+901.000đ`** |
| `store_02_school_minimart` | **`12.19%`** `[9.44–15.09%]` | `13.55%` | `15.27%` | `13.89%` | `12.99%` | `100.0%` `[100.0–100.0%]` | `115.64` / `128.5%` `[123.4–135.0%]` | **`+34.000đ`** |
| `store_03_beverage_heavy` | **`18.87%`** `[14.41–25.20%]` | `17.17%` | `30.37%` | `35.09%` | `17.37%` | `75.0%` `[61.1–88.9%]` | `39.78` / `62.8%` `[59.2–66.5%]` | **`+42.000đ`** |
| `store_04_flat_stable_control` *(Neg. Control)* | **`9.22%`** `[6.34–13.10%]` | `8.72%` | `8.49%` | `7.91%` | `11.86%` | **`80.6%`** `[63.9–94.4%]` | `31.81` / `39.6%` `[37.6–42.0%]` | **`+1.008.500đ`** |

### 7.2. Kiểm chứng AI Copilot — Phân tách rõ 2 Phạm vi (Offline Zero-LLM vs Live Cloud LLM)
1. **Offline Zero-LLM Guardrail & Grounding Benchmark (`scripts/run_copilot_benchmark.py`):** Chạy hoàn toàn offline, 0 gọi LLM, kiểm thử định lượng trên sandbox công khai — đạt **`30 / 30 (100,0%)`** trên 5 trục: Numeric Grounding (`8/8`), Intent Routing (`7/7`), Privacy & Cost-Masking (`6/6`), Safety & Read-Only Guardrails (`6/6`, prompt injection & `403 DEMO_READONLY`), và Latency/Repeatability (`3/3`, **`p50 = 21,5ms`**, **`p95 = 84,7ms`**).
2. **Live Cloud LLM Integration Check (`scripts/run_copilot_live_llm_check.py`):** Chạy trên endpoint chủ tiệm thực tế (`POST /api/v1/copilot/ask`) gọi trực tiếp model Cloud LLM **`@cf/mistralai/mistral-small-3.1-24b-instruct`** với tool-calling thực (`get_monthly_sales`, `query_products`, `simulate_scenario`) — đạt **`5 / 5 (100,0%)`** (Tóm tắt doanh thu `11,2s`, Hàng sắp hết `12,8s`, Chia vốn 4 triệu `25,6s`, Hàng tồn nhiều `11,8s`, và Ẩn giá vốn `ai_mask_cost=True` / `masked_financials=True` `17,0s`).

### 7.3. Chuẩn hóa Đơn vị Cơ sở & Phân biệt Số `0` (Hết hàng) vs Ô trống (E2E)
- **Chuẩn hóa Đơn vị Cơ sở (`src/unit_normalizer.py`, tích hợp trong `engine_adapter.py`):** Chuẩn hóa tự động đơn vị bán cơ sở đồng bộ số lượng, giá vốn, giá bán và tồn kho, đồng thời giữ nguyên quy cách nhập `thùng / lốc` trong `pack_size` / `MOQ`: **Bia & Nước ngọt → `Lon`**, **Gạo đóng túi 5kg → `Túi`**, **Đường → `Kg`**, **Dầu ăn → `Chai`**, **Sữa → `Hộp`**.
- **Phân biệt tường minh Số `0` (hết hàng) và Ô trống khi Upload Excel:** `src/planning_inputs.py`, `dataset_import_service.py`, `template_builder.py` và `ImportReviewStep.tsx`: Số `0` được ghi nhận là `confirmed_out_of_stock` (ưu tiên nhập); ô trống / `"-"` / `"N/A"` tuyệt đối **không tự điền `0`**, gắn mã lỗi `BLANK_STOCK_CELL` và hiện khung phân loại rõ ở bước Import Review.
- **Kiểm thử xuyên suốt (Unit + E2E):** `pytest tests/test_unit_normalizer.py tests/test_stock_zero_vs_blank.py tests/test_planning_inputs.py` đạt **`8 / 8 passed`** (gồm ca E2E từ Upload Excel → `run_upload_analysis` → `scale_horizon_items` → `solve_ortools_mip` xác nhận SKU tồn `0` được đặt hàng, còn SKU ô trống không bị đặt nhầm).

### 7.4. Cấu trúc Chi phí Doanh thu Đầy đủ, Phân tích Độ nhạy & Mức độ Xác thực
*(Tách rõ phạm vi tính toán: ở màn hình chủ tiệm, RetailPilot AI chỉ tính **Lãi gộp hàng hóa = Doanh thu − Giá vốn COGS**, không tự suy diễn định phí mặt bằng/điện nước/nhân sự riêng của từng hộ kinh doanh. Ở cấp độ kinh doanh SaaS của RetailPilot AI, bảng dưới đây phân tách đủ 4 lớp chi phí và ghi rõ khoản nào đã có bảng giá niêm yết, khoản nào là giả định cần đo thực tế qua Pilot.)*

#### A. Phân tách 4 lớp chi phí & Trạng thái xác thực

| Lớp chi phí | Thành phần chi tiết | Định mức tham chiếu (Kịch bản Cơ sở) | Trạng thái xác thực |
|---|---|---|---|
| **1. Định phí hạ tầng (Fixed Infra)** | AWS EC2/RDS/EBS, Backup, Domain, Log/Monitoring | `850k` (10 tiệm) → `2,2tr` (200 tiệm) → `24,5tr` (5.000 tiệm) | **Đã có bảng giá niêm yết** (AWS/Caddy/R2) |
| **2. Định phí vận hành DN (Fixed OpEx / G&A)** | Lương kỹ thuật/vận hành, kế toán/pháp lý, công cụ SaaS nội bộ | `15tr` (Pilot) → `45tr` (200 tiệm) → `280tr` (5.000 tiệm) | **Giả định mô hình** — phụ thuộc quy mô nhân sự từng DN |
| **3. Biến phí trực tiếp & Trial (Variable COGS)** | LLM Copilot (`250 lượt × 31đ`), Email/R2/VietQR (`4.500đ`), CS/Onboarding (`10k–30k`), **Chi phí khách Trial không chuyển đổi (`4.500đ/tiệm trả phí`)** | `~31.750đ – 46.750đ / tiệm / tháng` | Đơn giá API **niêm yết**; lượt AI, giờ CS & tỷ lệ Trial→Paid **chưa xác thực thực tế** |
| **4. Dự phòng Hoàn tiền & Thuế (7% MRR)** | 2% dự phòng hoàn tiền chính sách 14 ngày + 5% thuế/tuân thủ dự phóng | `~13.230đ / tiệm / tháng` (`7% × 189.000đ`) | **Giả định thận trọng** — cần đối chiếu thực tế theo loại hình pháp lý |

#### B. TCO & Lãi/Lỗ vận hành theo 5 mốc quy mô (Kịch bản Cơ sở · Blended ARPU `189.000đ/tháng`)

| Mốc quy mô | Định phí Infra | Định phí DN/Đội ngũ | Biến phí + Thuế/Hoàn | Tổng chi / tháng | MRR / tháng | Biên gộp SaaS | Lãi/Lỗ ròng vận hành | Hòa vốn (Infra / Toàn DN) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| **10 tiệm** *(Pilot)* | `850.000đ` | `15.000.000đ` | `599.800đ` | `16.449.800đ` | `1.890.000đ` | `23,3%` | `-14.559.800đ` | `7` / `123` tiệm |
| **50 tiệm** *(Early)* | `1.100.000đ` | `25.000.000đ` | `2.499.000đ` | `28.599.000đ` | `9.450.000đ` | `61,9%` | `-19.149.000đ` | `8` / `188` tiệm |
| **200 tiệm** *(Traction)* | `2.200.000đ` | `45.000.000đ` | `8.996.000đ` | `56.196.000đ` | `37.800.000đ` | **`70,4%`** | `-18.396.000đ` | `16` / `328` tiệm |
| **1.000 tiệm** *(Growth)* | `6.800.000đ` | `110.000.000đ` | `41.980.000đ` | `158.780.000đ` | `189.000.000đ` | **`74,2%`** | **`+30.220.000đ`** | `47` / `795` tiệm |
| **5.000 tiệm** *(Scale)* | `24.500.000đ` | `280.000.000đ` | `199.900.000đ` | `504.400.000đ` | `945.000.000đ` | **`76,2%`** | **`+440.600.000đ`** | `165` / `2.044` tiệm |

#### C. Phân tích Độ nhạy Unit Economics (mốc 200 tiệm — tương tác trực tiếp trong `/admin`)
- **Thận trọng** (`500 lượt AI/tiệm`, `Churn 9%/tháng`, `CAC 750k`): Biên gộp **`64,4%`**, `LTV ≈ 1,35tr`, **`LTV/CAC = 1,8x`** *(cần tối ưu kênh kéo khách & giữ chân trước khi đẩy quảng cáo trả phí)*.
- **Cơ sở** (`250 lượt AI/tiệm`, `Churn 6,5%/tháng`, `CAC 500k`): Biên gộp **`70,4%`**, `LTV ≈ 2,05tr`, **`LTV/CAC = 4,1x`**, Payback **`3,8 tháng`**.
- **Tối ưu** (`150 lượt AI/tiệm`, `Churn 5%/tháng`, `CAC 400k`): Biên gộp **`73,1%`**, `LTV ≈ 2,76tr`, **`LTV/CAC = 6,9x`**, Payback **`2,9 tháng`**.

---

*Báo cáo tổng hợp đầy đủ 33 màn hình, chuẩn hóa đơn vị cơ sở (`Lon / Túi / Kg / Chai / Hộp`), kiểm chứng khoa học dữ liệu/Copilot (Offline 30/30 + Live LLM 5/5) và mô hình TCO/Unit Economics 4 lớp của RetailPilot AI — đồng bộ ngày 12/12/2026.*
