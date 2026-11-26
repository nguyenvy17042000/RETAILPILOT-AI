# HƯỚNG DẪN ĐỊNH HƯỚNG & DẪN DẮT ĐỒNG ĐỘI — RETAILPILOT AI

> **Tài liệu dành cho Project Lead / Trưởng nhóm** để onboard đồng đội mới trong 30 phút, phân vai không chồng chéo, kiểm soát chất lượng code/demo và phối hợp vận hành AWS EC2 Production hoặc pilot khách hàng.
>
> - **Phiên bản đồng bộ:** `26/11/2026` *(hậu Phase 01–05, triển khai AWS EC2 Production & hoàn tất Audit UI/UX P0 + P1 + P2)*
> - **Trạng thái kiểm tra gần nhất:** `py_compile` (31 file Python sửa đổi), `npx tsc --noEmit` (`0` lỗi TypeScript) và `npm run build` đều xanh; bản live phục vụ HTTP `200`
> - **Quy mô bộ test trên repo:** `8` file test lõi (`tests/`), `23` file test API (`tests_api/`), `18` file test Frontend (`web/src/__tests__/`)
> - **Bản chạy live:** `https://retailpilot.tutorhub.id.vn`

---

## 1. Kịch bản Onboarding đồng đội trong 30 phút đầu

Khi có thành viên mới (hoặc cần đồng bộ lại cả nhóm sau đợt cập nhật lớn), hãy dẫn họ đi đúng 4 bước sau:

| Thời lượng | Bạn (Lead) cần làm gì | Kết quả đồng đội cần nắm |
| --- | --- | --- |
| **0–5 phút** | Giải thích định vị sản phẩm bằng 1 câu và mở trực tiếp trang web live | Hiểu rõ: *KiotViet quản lý bán hàng; RetailPilot AI quyết định nhập gì, nhập bao nhiêu và chia đúng số vốn đang có.* |
| **5–15 phút** | Giải thích kiến trúc 4 tầng (Mục 2), mở 5 không gian chính của Chủ tiệm (`/app*`), luồng kết nối/thanh toán (`/app/connect`, `/app/checkout`) và cổng quản trị `/admin` 10 mục | Biết request đi từ đâu tới đâu; phân biệt rõ **Lõi toán học (`src/`)**, **Backend SaaS (`api/`)**, **Giao diện (`web/`)** và **Hạ tầng EC2 (`deploy/`)**. |
| **15–25 phút** | Cho đồng đội tự dựng môi trường local theo Mục 3, kiểm tra build Frontend & chạy thử server | Máy của đồng đội chạy được tại `http://127.0.0.1:8000` (hoặc `5173`) và xác nhận luồng xác minh email nội bộ qua terminal. |
| **25–30 phút** | Chốt **vai trò phụ trách** (Mục 4), gửi **Quy tắc đỏ** (Mục 7) và giao **1 task nhỏ đầu tiên** có tiêu chí nghiệm thu rõ | Đồng đội bắt tay làm được ngay mà không làm vỡ code hay chạm nhầm luồng của người khác. |

---

## 2. Bức tranh kiến trúc & Bản đồ màn hình thực tế

```mermaid
flowchart LR
    UI["Frontend SPA<br/>web/src/ (React 19 + TS + Tailwind v4 + React Query)"]
    API["Backend SaaS<br/>api/ (FastAPI · 14 routers · 28 services · 31 bảng ORM)"]
    CORE["Lõi AI & Tối ưu<br/>src/ (Python thuần · ML Walk-forward + OR-Tools MIP)"]
    INFRA["Production & Tích hợp<br/>AWS EC2 Docker (PostgreSQL 16 + Caddy + Scheduler + Backup)<br/>KiotViet API · Resend/SMTP · VietQR · Cloudflare Edge/LLM"]

    UI <-->|"REST JSON + SSE Streaming"| API
    API -->|"Deterministic (không để LLM bịa số)"| CORE
    API <--> INFRA
```

### Bản đồ tuyến đường thực tế (`web/src/App.tsx`)

1. **Trang công khai & Xác thực (Public / Auth):**
   - `/`, `/pricing`, `/help` (`HelpCenterPage.tsx`), `/terms`, `/privacy`, `/refund-policy` (`LegalPage.tsx`).
   - `/login`, `/register` (`AuthPage.tsx`), `/verify-email` (`VerifyEmailPage.tsx`), `/forgot-password` (`ForgotPasswordPage.tsx`), `/reset-password` (`ResetPasswordPage.tsx`).
2. **5 không gian làm việc chính của Chủ tiệm (`AppShell.tsx` — thanh điều hướng đáy Mobile 5 tab kèm `Cài đặt`):**
   - **`/app` — Tổng quan (`HomePage.tsx`):** *Việc cần làm hôm nay*, top 4 mặt hàng khẩn cấp, dự báo `7 / 14 / 30 ngày`, biểu đồ doanh thu (`TB toàn kỳ · TB 3 tháng · Dự báo`), thẻ biến động vốn tồn nhiều 30 ngày và trạng thái gói dùng thử/hết hạn rõ ràng (`Gia hạn để lên đơn nhập`).
   - **`/app/orders` — Nhập hàng (`OrdersPage.tsx`):**
     - Tab `Lập đơn mới`: thanh chọn vốn 1 hàng gọn (`Tiết kiệm` / `Cân bằng` / `Mở rộng` + nhập vốn khác) kèm nút **`So sánh các mức vốn`** mở modal (`BudgetComparisonCard.tsx`), nút **`Bỏ chọn`** (có Hoàn tác), thanh tổng kết bám đáy gọn trên mobile, và `OrderItemDetailDrawer.tsx` đồng bộ chỉnh số lượng trực tiếp.
     - Tab `Lịch sử đơn nhập` (`OrderHistoryPanel.tsx`): phân biệt rõ `Đã chốt · Chưa tạo phiếu KiotViet` và `Đã tạo phiếu KiotViet`, hỗ trợ đánh dấu đã nhận hàng, đối soát phiếu bị hủy trên KiotViet, tải Excel/ZIP 6 cột KiotViet, tải PDF phiếu nhập & sao chép tin nhắn Zalo theo từng nhà cung cấp.
   - **`/app/products` — Hàng hóa (`InventoryPage.tsx`):** 5 bộ lọc KPI thống nhất (`Tất cả`, `Sắp hết`, `Tồn nhiều`, `Đang có hàng về`, `Thiếu giá vốn`), chi tiết `ProductDetailDrawer.tsx` tích hợp công cụ **`Tính giá xả hàng`** (`OverstockReleasePanel.tsx`).
   - **`/app/assistant` — Trợ lý AI (`CopilotPage.tsx`):** Streaming SSE thời gian thực, nhắc `@` mặt hàng/nhà cung cấp, bắt buộc đối chiếu dữ liệu kho và danh mục KiotViet thực tế (ở cả chế độ thông minh và chế độ cơ bản/fallback — tuyệt đối không bịa mặt hàng), bảng `StoreRulesPanel.tsx`, xác nhận 2 bước trước thao tác ghi, và nút `Ẩn giá vốn`.
   - **`/app/settings` — Cài đặt (`AccountPage.tsx` — đã tinh gọn từ 10 tab xuống đúng 5 mục):**
     1. **`Kết nối KiotViet`** (`kiotviet`): `PosSyncPanel.tsx`, báo cáo chất lượng dữ liệu đầy đủ (`SyncDiagnosticsCard.tsx`), lịch sử đồng bộ và các bản dữ liệu đã lưu.
     2. **`Cửa hàng & bản tin`** (`store`): thông tin cửa hàng, **Mức dự phòng sức bán mặc định** (`An toàn` / `Cân bằng` / `Mở rộng`), và `MorningDigestSettingsCard.tsx` (tắt/bật, khung giờ gửi, mẫu bản tin thu gọn).
     3. **`Trợ lý AI`** (`ai`): chọn `Chế độ cơ bản` / `Trợ lý AI thông minh`, bật/tắt `Ẩn giá vốn`, `StoreRulesPanel.tsx` và `AiUsageAndAuditPanel.tsx` (nhật ký thu gọn).
     4. **`Tài khoản & bảo mật`** (`account`): `AccountProfileSection.tsx`, `AccountSecuritySection.tsx`, `AccountSessionsSection.tsx`, và vùng nguy hiểm thu gọn (`AccountDeleteSection.tsx` tự phục vụ xóa tài khoản/dữ liệu).
     5. **`Gói cước & hỗ trợ`** (`billing`): trạng thái gói hiện tại, banner đơn chờ thanh toán (có nút **`Hủy đơn`**), lịch sử giao dịch/hoàn tiền, biên nhận PDF và `AccountSupportSection.tsx` gửi/trao đổi phiếu hỗ trợ.
3. **Các màn hình luồng phụ & Admin Portal:**
   - `/app/connect` (`ConnectKiotVietPage.tsx`): kết nối KiotViet 3 bước chọn chi nhánh hoặc bấm **`Xem thử dữ liệu mẫu ngay`** để trải nghiệm tức thì.
   - `/app/checkout` (`CheckoutPage.tsx`): hiển thị bảng gói, **chỉ tạo mã VietQR khi chủ tiệm bấm `Tạo mã thanh toán VietQR`**, cho phép bấm **`Hủy đơn & chọn gói khác`**, hiển thị nguyên văn số tài khoản & nội dung chuyển khoản (không cắt chữ).
   - `/app/payment/result` (`PaymentResultPage.tsx`): kết quả thanh toán, đối soát tự động và tải tệp biên nhận PDF.
   - `/admin` (`AdminPage.tsx` — bảo vệ bởi `RequireAdmin`): **Bảng quản trị 10 mục** (`Tổng quan`, `Khách hàng`, `Cửa hàng`, `Gói dịch vụ`, `Thanh toán`, `Kết nối KiotViet`, `Sử dụng AI`, `Hỗ trợ khách hàng`, `Nhật ký hệ thống`, `Cấu hình`).
   - *(Các route cũ như `/app/inventory`, `/app/forecast`, `/app/copilot`, `/app/account`, `/app/account/data` vẫn có `LegacyRedirect` tự điều hướng sang 5 tuyến chuẩn mới.)*

---

## 3. Hướng dẫn dựng môi trường local cho thành viên mới

> **Lưu ý cho Lead trước khi chia sẻ code:** Nếu nhóm chưa có Git remote chung, hãy tạo **1 repository Git private** (GitHub/GitLab), giữ nguyên `.gitignore` sẵn có (đã chặn `.env`, `retailpilot.db*`, `node_modules/`, `web/dist/`), rồi mỗi thành viên làm trên 1 nhánh riêng (`feat/<ten-viec>` hoặc `fix/<ten-loi>`).

### Yêu cầu máy thành viên
- **Python 3.11+** (Docker production dùng `python:3.12-slim`)
- **Node.js 20+** (Docker production build bằng `node:22-alpine`) và `npm`

### Các bước cài đặt (chạy trong thư mục `retailpilot_ai/`)

```powershell
# 1. Tạo file cấu hình local từ mẫu (local dev chạy ngay bằng SQLite + email console)
cd retailpilot_ai
Copy-Item .env.example .env

# 2. Cài phụ thuộc Python (dùng requirements-api.txt; production/PostgreSQL dùng thêm requirements-prod.txt)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-api.txt

# 3. Cài phụ thuộc Frontend & build thử 1 lần
cd web
npm install
npm run build
cd ..
```

### 2 chế độ chạy hằng ngày

- **Chế độ A — Làm Backend / Demo giống bản production (1 terminal):**
  ```powershell
  cd retailpilot_ai
  python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
  ```
  Mở `http://127.0.0.1:8000` *(Swagger nằm tại `http://127.0.0.1:8000/docs` khi `APP_ENV=development`)*.
  *Lưu ý:* Khi sửa code Frontend ở chế độ này, phải chạy lại `cd web; npm run build`.

- **Chế độ B — Làm Frontend có Hot-Reload nhanh (2 terminal song song):**
  - Terminal 1 (Backend): `cd retailpilot_ai; python -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload`
  - Terminal 2 (Frontend): `cd retailpilot_ai\web; npm run dev` → mở `http://localhost:5173`.

- **Lưu ý xác minh tài khoản khi chạy local:** Với `EMAIL_PROVIDER=console` trong `.env.example`, mã xác minh email và đặt lại mật khẩu được in trực tiếp ra log terminal của `uvicorn` (không gửi email thật ra ngoài).

---

## 4. Cách phân vai & phạm vi sở hữu trong nhóm

Chia phạm vi thư mục rõ ràng ngay từ đầu để tránh xung đột khi nhiều người cùng làm:

### Vai 1 — Backend & Lõi AI (`src/`, `api/`, `tests/`, `tests_api/`)
- **Tài liệu đọc trước:** [README.md](../README.md) → [BAO_CAO_HIEN_TAI_RETAILPILOT_AI.md](../BAO_CAO_HIEN_TAI_RETAILPILOT_AI.md) → `api/models.py` → `api/routers/`.
- **Nhiệm vụ chính:** Logic dự báo & tối ưu vốn (`src/`), đồng bộ KiotViet 2 chiều (`pos_sync_service.py`, `kiotviet_po_service.py`), Copilot Agentic v3 + fallback (`copilot_*.py`), Billing/VietQR/hủy đơn (`billing.py`, `billing_service.py`), bảo mật & Admin API.
- **Nguyên tắc bắt buộc:**
  - Mọi con số tồn kho, dự báo, phân bổ vốn phải lấy từ lõi Python (`src/`) và dữ liệu kho thật trong DB — **tuyệt đối không để LLM tự bịa số hay bịa tên hàng không có trong danh mục KiotViet**.
  - Mọi truy vấn dữ liệu cửa hàng phải lọc chặt theo `store_id`, kiểm tra quyền (`owner` / `admin` / `staff`), và giữ tách biệt luồng dữ liệu mẫu (`is_demo=True`, dọn sạch đơn mẫu khi thoát) khỏi gian hàng KiotViet thật.
  - Mọi thông báo lỗi API trả về cho khách hàng (bao gồm cả `RequestValidationError` trong `api/main.py`), email và tệp xuất Excel/PDF phải viết tiếng Việt dễ hiểu, không lộ HTTP status code, tên bảng/thuật toán nội bộ.

### Vai 2 — Frontend & Trải nghiệm người dùng (`web/src/`, `web/src/__tests__/`)
- **Tài liệu đọc trước:** `web/src/App.tsx` → `web/src/lib/api.ts` → [docs/superpowers/specs/2026-11-25-ia-simplification-design.md](./superpowers/specs/2026-11-25-ia-simplification-design.md).
- **Nhiệm vụ chính:** Giao diện React 19 + TypeScript + Tailwind v4, tối ưu trải nghiệm mobile (`390px` không tràn ngang, không thanh cuộn đôi), giữ tính nhất quán xuyên suốt các màn hình.
- **Nguyên tắc bắt buộc:**
  - Giữ đúng 5 tuyến chính trong `AppShell` và đúng 5 mục trong `Cài đặt` (`AccountPage.tsx`).
  - **Chuẩn ngôn ngữ khách hàng thuần Việt:** Tuyệt đối không để lọt thuật ngữ kỹ thuật/nhà cung cấp hạ tầng ra UI khách hàng (`Cloudflare Workers AI`, `ADMIN_API_KEY`, `NAPAS 247`, `SePay`, `PayOS`, `OR-Tools`, `MIP`, `Solver`, `Fallback`, `SQL`, `OTP`, `SKU`, `MOQ`, `NCC`, `SL`, `ĐVT`, `ZIP`, `72 byte`, `IP: ...`, `mã băm`, `file`). Chỉ giữ nhãn `Client ID` và `Mã bảo mật` tại màn hình hướng dẫn kết nối KiotViet; dùng dấu chấm phân cách hàng nghìn cho tiền Việt (`199.000đ`).
  - Không lồng `<div>` hoặc `<p>` bên trong `<button>` (dùng `<span>` với `block`/`flex`).
  - Khi chỉnh sửa component có sẵn test (`ForecastPage.tsx`, `BudgetComparisonCard.tsx`, `PaywallModal.tsx`, `CopilotDrawer.tsx`, `ImpactReportCard.tsx`...), phải giữ tương thích interface/props đang được `web/src/__tests__/` sử dụng để `npx tsc --noEmit` luôn xanh.

### Vai 3 — QA, Kiểm chứng KiotViet, Pilot & Thuyết trình
- **Tài liệu đọc trước:** [docs/user-guide/HUONG_DAN_SU_DUNG_RETAILPILOT_AI.md](./user-guide/HUONG_DAN_SU_DUNG_RETAILPILOT_AI.md) → [docs/DANH_GIA_KIOTVIET_VA_KHA_NANG_THUONG_MAI_2026-11-25.md](./DANH_GIA_KIOTVIET_VA_KHA_NANG_THUONG_MAI_2026-11-25.md).
- **Nhiệm vụ chính:** Kiểm thử thủ công end-to-end (Desktop & Mobile `390px`) với gian hàng KiotViet thật, đối soát tồn kho & giá vốn khớp KiotViet, kiểm tra độ sạch ngôn ngữ, luyện demo thuyết trình và dẫn khách hàng pilot.
- **Kịch bản Demo 5 phút hiệu quả nhất (đã cập nhật theo giao diện mới):**
  1. **Khởi động nhanh (`/app/connect`):** Cho thấy 3 bước kết nối KiotViet chọn đích danh 1 chi nhánh, hoặc nút `Xem thử dữ liệu mẫu ngay` cho khách mới.
  2. **Tổng quan & Hàng hóa (`/app`, `/app/products`):** Chỉ ra khối `Việc cần làm hôm nay`, top 4 mặt hàng sắp hết hàng cần nhập, tồn kho + hàng đang về (`+X`), ngăn chi tiết hàng hóa kèm công cụ `Tính giá xả hàng`.
  3. **Điểm "ăn tiền" nhất — Nhập hàng (`/app/orders`):** Giữ cùng kỳ `7 ngày`, đổi nhanh mức vốn `Tiết kiệm / Cân bằng / Mở rộng` hoặc nhập vốn tùy chỉnh; mở modal **`So sánh các mức vốn`** để minh họa đánh đổi rủi ro thiếu hàng & lãi gộp; thử bấm **`Bỏ chọn`** (và **`Hoàn tác`**) hoặc sửa số lượng ngay trong `OrderItemDetailDrawer`.
  4. **Chốt đơn & Thực thi:** Bấm **Chốt & lưu đơn nhập** → xem trong `Lịch sử đơn nhập` trạng thái rõ ràng (`Đã chốt · Chưa tạo phiếu KiotViet`), sao chép tin nhắn Zalo theo từng nhà cung cấp, xuất tệp Excel KiotViet / PDF phiếu nhập, hoặc đẩy Phiếu tạm `PNxxxxxx` & đối soát KiotViet.
  5. **Trợ lý AI (`/app/assistant`) & Cài đặt 5 mục (`/app/settings`):** Hỏi câu thực tế về hàng tồn nhiều / điều chuyển vốn từ danh mục thật, cho thấy nút `Ẩn giá vốn` và cấu trúc `Cài đặt` gọn 5 tab (tích hợp báo cáo chất lượng dữ liệu + bản tin sáng + hủy đơn thanh toán).

### Vai 4 — DevOps, AWS EC2 Production & Vận hành Admin (`deploy/`, `docker-compose.prod.yml`, `cloudflare/`, `/admin`)
- **Tài liệu đọc trước:** [deploy/AWS_EC2_DEPLOY_GUIDE.md](../deploy/AWS_EC2_DEPLOY_GUIDE.md) → [docker-compose.prod.yml](../docker-compose.prod.yml) → [deploy/deploy_to_ec2.ps1](../deploy/deploy_to_ec2.ps1) → [cloudflare/README.md](../cloudflare/README.md).
- **Nhiệm vụ chính:** Vận hành cụm **AWS EC2 Ubuntu 24.04 + Docker Compose (`db`, `app`, `scheduler`, `caddy`, `backup`)**, quản lý Security Group / Elastic IP / Cloudflare DNS, chạy sao lưu & diễn tập khôi phục PostgreSQL 16 (`deploy/backup_postgres.sh`), và vận hành `/admin` 10 mục (duyệt giao dịch VietQR, hoàn tiền, phiếu hỗ trợ, Audit Log, Feature Flags).

---

## 5. Bản đồ tra cứu nhanh: "Sửa việc gì thì mở file nào?"

| Cần làm / Cần sửa | Mở các file này |
| --- | --- |
| Làm sạch dữ liệu, lọc hóa đơn hủy, cắt PII | `src/cleaner.py`, `src/planning_inputs.py` |
| Thuật toán dự báo nhu cầu Walk-forward ML | `src/forecasting.py`, `src/analytics.py`, `api/services/engine_adapter.py` |
| Thuật toán chia vốn OR-Tools MIP, FIFO, pack/MOQ | `src/optimizer.py`, `src/simulator.py` |
| Đăng ký, đăng nhập, xác minh email, phiên đăng nhập, tự xóa tài khoản | `api/routers/auth.py`, `api/services/account_security.py`, `api/services/trial_service.py`, `web/src/components/settings/` |
| Đồng bộ KiotViet, chuẩn hóa lỗi, chẩn đoán thiếu giá vốn | `api/services/pos_sync_service.py`, `api/services/pos_adapters.py`, `api/services/pos_sync_progress.py`, `api/routers/pos_sync.py`, `api/schemas.py` |
| Lịch đồng bộ đêm UTC+7, cảnh báo tồn thấp & PostgreSQL advisory lock | `api/services/pos_scheduler.py`, `docker-compose.prod.yml` |
| Đơn nhập, xuất Excel/ZIP KiotViet, PDF phiếu nhập, Zalo, Phiếu tạm `PN` | `api/routers/orders.py`, `api/services/kiotviet_po_service.py`, `api/services/pdf_export.py` |
| Giao diện Nhập hàng, modal so sánh vốn, chi tiết & lịch sử đơn | `web/src/pages/OrdersPage.tsx`, `web/src/components/BudgetComparisonCard.tsx`, `web/src/components/OrderItemDetailDrawer.tsx`, `web/src/components/OrderHistoryPanel.tsx`, `web/src/components/SupplierSlipCard.tsx` |
| Tổng quan, Hàng hóa, Kết nối KiotViet & Thẻ chẩn đoán | `web/src/pages/HomePage.tsx`, `web/src/pages/InventoryPage.tsx`, `web/src/pages/ConnectKiotVietPage.tsx`, `web/src/components/SyncDiagnosticsCard.tsx`, `web/src/components/OverstockReleasePanel.tsx` |
| Trợ lý AI Agentic v3, grounding & fallback cục bộ | `api/routers/copilot.py`, `api/services/copilot_*.py`, `web/src/pages/CopilotPage.tsx`, `web/src/components/copilot/` |
| Gói cước, VietQR, hủy đơn chờ, biên nhận PDF, hoàn tiền, webhook | `api/routers/billing.py`, `api/services/billing_service.py`, `api/services/vietqr_service.py`, `api/services/receipt_pdf.py`, `api/routers/webhooks.py`, `web/src/pages/CheckoutPage.tsx`, `web/src/pages/PaymentResultPage.tsx`, `web/src/components/PaywallModal.tsx` |
| Cài đặt 5 tab, Thông báo, Bản tin sáng, Hỗ trợ, Trợ giúp & Pháp lý | `web/src/pages/AccountPage.tsx`, `api/routers/store.py`, `api/routers/notifications.py`, `api/routers/support.py`, `api/services/morning_digest_service.py`, `api/services/in_app_notifications.py`, `api/services/email_*.py`, `web/src/pages/HelpCenterPage.tsx`, `web/src/pages/LegalPage.tsx` |
| Bảng điều khiển Admin 10 mục, Feature Flags & Audit Log | `api/routers/admin.py`, `api/routers/admin_ops.py`, `api/routers/admin_platform.py`, `api/services/admin_audit.py`, `api/services/feature_flags.py`, `web/src/pages/AdminPage.tsx`, `web/src/components/admin/` |
| Hạ tầng AWS EC2, Docker Compose, Caddy HTTPS, PostgreSQL, Rate-limit & Backup | `deploy/AWS_EC2_DEPLOY_GUIDE.md`, `deploy/deploy_to_ec2.ps1`, `deploy/ec2_bootstrap.sh`, `deploy/Caddyfile`, `deploy/backup_postgres.sh`, `scripts/migrate_sqlite_to_postgres.py`, `api/config.py`, `api/main.py`, `api/services/rate_limit.py` |

---

## 6. Quy trình giao việc, Quality Gate & Deploy EC2

### Mẫu giao 1 task cho đồng đội (copy dùng ngay)
```text
[Tên task]: (ví dụ: Cập nhật bộ lọc nhà cung cấp trên trang Hàng hóa)
- Người phụ trách: ...
- Phạm vi file dự kiến chạm: web/src/pages/InventoryPage.tsx, web/src/__tests__/...
- Hành vi mong muốn (Tiêu chí nghiệm thu):
  1. ...
  2. ...
- Yêu cầu trước khi bàn giao:
  - Chạy đủ Quality Gate phù hợp phạm vi sửa (dán log kết quả)
  - Kiểm tra cả Desktop 1440px và Mobile 390px không tràn ngang, câu chữ thuần Việt
  - Không sửa file ngoài phạm vi hoặc commit .env / retailpilot.db* / *.pem
```

### Lệnh kiểm tra chuẩn trước khi merge hoặc deploy

```powershell
# 1. Kiểm tra nhanh cú pháp Python (nhanh, bắt buộc trước mỗi lần deploy)
cd retailpilot_ai
python -m py_compile api/main.py api/routers/*.py api/services/*.py src/*.py

# 2. Bộ kiểm thử tự động Backend + Lõi AI (8 file tests/ + 23 file tests_api/)
python -m pytest tests tests_api -q

# 3. Kiểm tra TypeScript, Vitest (18 file) & Build Frontend
cd web
npx tsc --noEmit
npx vitest run
npm run build
```

### Quy trình đẩy code lên Production EC2 & kiểm tra sau deploy

```powershell
# 1. Đảm bảo Security Group của EC2 mở cổng 22 đúng IP hiện tại (/32) của bạn
# 2. Deploy cập nhật code KHÔNG ghi đè .env hay database production:
cd retailpilot_ai
.\deploy\deploy_to_ec2.ps1 -Ec2Host <EC2_PUBLIC_IP> -KeyPath "$env:USERPROFILE\Downloads\retailpilot-sg.pem"
```

*Checklist xác nhận sau khi container khởi động lại:*
1. Đợi tối đa `30–45 giây` (do `Caddyfile` kiểm tra upstream theo chu kỳ 30 giây) rồi kiểm tra bằng `curl.exe` *(không dùng `Invoke-WebRequest` trên Windows PowerShell 5.1 nếu thiếu `-UseBasicParsing` vì dễ bị treo)*:
   ```powershell
   curl.exe -sS -m 10 "https://retailpilot.tutorhub.id.vn/api/v1/health"
   ```
   Phải trả `200 {"status":"ok"}`.
2. `GET /` trả `200` và HTML trỏ đúng tệp `assets/index-*.js` vừa build trong Docker.
3. Kiểm tra nhanh các trang công khai (`/`, `/pricing`, `/help`, `/privacy`, `/login`) trên cả Desktop `1440px` và Mobile `390px`: `0` lỗi console, `0` tràn ngang, không lộ từ khóa kỹ thuật.

---

## 7. Quy tắc đỏ (Tuyệt đối không vi phạm)

1. **Tuyệt đối không commit hoặc chia sẻ công khai:** `.env`, `retailpilot.db*`, khóa `.pem` SSH của EC2, khóa KiotViet thật (`Client ID` / `Mã bảo mật`), API key Resend/Cloudflare/LLM, hoặc dữ liệu cửa hàng thật.
2. **Không mở SSH (`22/tcp`) cho `0.0.0.0/0` trên AWS Security Group:** Chỉ mở `/32` đúng IP hiện tại của người deploy.
3. **Không truyền `-EnvFile` hoặc `-UploadSqliteForMigration` lên EC2 đã chạy live** trừ khi có chủ đích ghi đè cấu hình hoặc migrate DB mới — tránh ghi đè `.env` và dữ liệu PostgreSQL của khách hàng.
4. **Không dùng khóa/mật khẩu yếu ở production:** `APP_ENV=production` sẽ chặn khởi động nếu `JWT_SECRET` / `CREDENTIAL_ENCRYPTION_KEY` yếu, còn mật khẩu mẫu, `EXPOSE_DEV_RESET_CODE=true`, hoặc `COOKIE_SECURE=false` trên `https://`. Để xoay khóa trên SQLite, dùng `python scripts/rotate_security_keys.py`.
5. **Không tắt/xóa assertion để làm xanh test giả tạo; không để lộ thuật ngữ kỹ thuật cho chủ tiệm:** Mọi lỗi hoặc tính năng mới phải giữ ngôn ngữ kinh doanh dễ hiểu.

---

## 8. Các lỗi đồng đội mới hay gặp nhất & cách xử lý nhanh

| Hiện tượng | Nguyên nhân phổ biến | Cách xử lý trong 30 giây |
| --- | --- | --- |
| `ssh` / `deploy_to_ec2.ps1` bị `Connection timed out` ở cổng 22 | IP mạng nhà/VPN vừa đổi (CGNAT), Security Group EC2 vẫn giữ IP cũ, hoặc nhiều phiên SSH liên tiếp bị rớt | Kiểm tra lại `curl.exe -sS https://checkip.amazonaws.com`, cập nhật inbound rule cổng `22/tcp` trên SG EC2 cho `<IP_MOI>/32`. Nếu `scp`/`extract` đã xong phần `[3/6]`, chạy 1 phiên SSH duy nhất vào `/opt/retailpilot` để build `docker compose -f docker-compose.prod.yml up -d --build`. |
| Lệnh `Invoke-WebRequest` trong PowerShell 5.1 bị treo không trả về | Thiếu `-UseBasicParsing` nên PowerShell chờ khởi tạo IE DOM parser | Luôn dùng `curl.exe -sS -m 10 <URL>` (hoặc `Invoke-WebRequest -UseBasicParsing`). |
| Vừa deploy EC2 xong vào domain thấy `502` / `503` trong vài chục giây đầu | Container `app` vừa recreate trong lúc Caddy đang chờ hết chu kỳ `health_interval 30s` | Đợi 30–45 giây rồi kiểm tra lại `curl.exe -sS -m 10 https://retailpilot.tutorhub.id.vn/api/v1/health`. |
| Sửa code React nhưng vào `127.0.0.1:8000` vẫn thấy giao diện cũ | Chưa chạy lại `npm run build` hoặc trình duyệt giữ cache | Chạy `cd web; npm run build`, bấm `Ctrl+Shift+R` (hoặc dùng `npm run dev` tại cổng `5173` khi code UI). |
| Đăng ký local nhưng không nhận được mã xác minh email | `EMAIL_PROVIDER=console` gửi mã ra terminal chứ không gửi Gmail | Xem terminal đang chạy `uvicorn` để lấy mã xác minh 6 chữ số. |
| Cài `requirements.txt` rồi chạy API báo thiếu `fastapi` / `uvicorn` | Cài nhầm tệp lõi thay vì tệp đầy đủ | Chạy `python -m pip install -r requirements-api.txt`. |
| Đồng bộ KiotViet xong nhưng tỷ lệ mặt hàng được phân tích thấp | Các mặt hàng chưa có **giá vốn** trên KiotViet | Xem chi tiết ngay trong `Cài đặt → Kết nối KiotViet` (`SyncDiagnosticsCard`), bổ sung giá vốn trên KiotViet rồi đồng bộ lại. |

---

## 9. Lộ trình phối hợp ưu tiên hiện tại của nhóm

1. **Thiết lập Git chuẩn & đồng bộ nhánh làm việc:** Đưa repo lên Git private với `.gitignore` hiện hành, mọi thành viên chạy ổn định cả chế độ local và quality gate.
2. **QA thực chiến luồng đăng nhập (`/app/*`) với gian hàng KiotViet thật:** Các trang công khai (`/`, `/pricing`, `/help`, `/privacy`, `/login`) đã smoke-check sạch trên production; nhóm cần test kỹ thêm chu kỳ lập đơn → đẩy Phiếu tạm `PN` → đối soát KiotViet → thanh toán/hủy đơn VietQR → bản tin sáng → Trợ lý AI sau khi đăng nhập tài khoản thật.
3. **Diễn tập vận hành Production:** Thực hành chạy `deploy/backup_postgres.sh` và **restore thử** sang DB test; kiểm tra định kỳ các job trong container `scheduler` và log trên `/admin`.
4. **Pilot 3–5 chủ tiệm tạp hóa / siêu thị mini:** Theo dõi qua 2–4 chu kỳ nhập hàng thật để đo độ phủ giá vốn, thời gian lên đơn và phản hồi ngôn ngữ/trải nghiệm trên điện thoại tại quầy bán hàng.
