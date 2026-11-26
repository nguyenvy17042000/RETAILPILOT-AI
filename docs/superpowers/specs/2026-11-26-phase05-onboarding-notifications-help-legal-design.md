# Phase 05 Design Spec — Onboarding, Dữ liệu mẫu, Chuông thông báo, Trợ giúp & Pháp lý

**Date:** 2026-11-26  
**Status:** Approved & Scheduled for Execution (`1. ĐỒNG Ý`, `2. Chọn A` — giữ `ai_mask_cost = False` mặc định)  
**Scope:** 4 trụ cột hoàn thiện trải nghiệm khách hàng thương mại SaaS, không viết/chạy test, không chạm production DB/live server.

---

## 1. Trụ cột 1 — Onboarding người dùng mới & Chế độ Dữ liệu mẫu (Sample Data Mode)

### Mục tiêu
Giúp chủ cửa hàng mới có lộ trình thiết lập 4 bước rõ ràng, không mất trạng thái khi F5 trang kết nối KiotViet, và có thể dùng thử ngay toàn bộ Dashboard / Dự báo / Lập đơn / Trợ lý AI bằng dữ liệu tạp hóa mẫu 7,5 tháng mà **không tốn 14 ngày dùng thử**.

### Thiết kế Backend
- **`Store.onboarding_dismissed_at`** (`TZDateTime`, nullable) trong `api/models.py`, bổ sung migration cộng thêm trong `api/db.py`.
- **Onboarding Endpoints (`api/routers/store.py`):**
  - `GET /api/v1/store/onboarding`: trả về `OnboardingStatusOut` (tiến độ 4 bước tính động từ DB: `verify_email`, `connect_kiotviet`, `first_order`, `explore_ai_or_digest`).
  - `POST /api/v1/store/onboarding/dismiss` (rate-limit `10/60s` theo store): đánh dấu đã ẩn checklist.
- **Demo Dataset Endpoints (`api/routers/datasets.py`):**
  - `POST /api/v1/datasets/demo` (owner-only, rate-limit `5/60s` theo store):
    - Trả `409 Conflict` nếu cửa hàng đã có dữ liệu thật (`not is_demo_mode and active_upload_id is not None` hoặc tồn tại `DatasetUpload` với `is_demo=False, status="ready"`).
    - Nếu đang ở chế độ mẫu sẵn và upload/snapshot còn hợp lệ, trả về `PosSyncRunResponse` hiện có (idempotent).
    - Ngược lại gọi **lazy import** `activate_store_demo_dataset()` từ `api/services/pos_scheduler.py` (tránh circular import vì `pos_scheduler` import `_build_snapshot_from_bundle` từ `datasets.py`).
    - Không kích hoạt dùng thử 14 ngày (`trial_claims` không bị ghi, `subscription.status` giữ nguyên `pending_activation`).
  - `DELETE /api/v1/datasets/demo` (owner-only, rate-limit `10/60s` theo store):
    - Xóa sạch `AnalysisSnapshot` và `DatasetUpload` gắn `is_demo=True`, đặt `store.is_demo_mode = False`, `store.active_upload_id = None` (không gọi `delete_store_storage` toàn thư mục store).

### Thiết kế Frontend
- `ConnectKiotVietPage.tsx`: nạp `GET /api/v1/pos-sync/config` khi mount để khôi phục `retailerName`, `autoSyncEnabled`, `syncHourVn`, `selectedBranchId` sau F5; bổ sung nút **"Trải nghiệm bằng dữ liệu mẫu (7,5 tháng)"** và liên kết gỡ lỗi sang `/help#kiotviet-api` & `/app/settings?section=support`.
- `NoDatasetCard.tsx`: thêm nút phụ **"Xem thử dữ liệu mẫu (7,5 tháng)"** cho chủ tiệm khi chưa có dữ liệu thật.
- `DemoModeBanner.tsx`: banner cảnh báo màu hổ phách trên `AppShell` khi `store.is_demo_mode === true` kèm nút `"Kết nối KiotViet ngay →"` và `"Thoát chế độ mẫu"`.
- `OnboardingChecklistCard.tsx`: hiển thị tiến độ 4 bước trên `HomePage.tsx` (tự ẩn khi hoàn thành 4/4 hoặc đã ẩn).
- `HomePage.tsx`: cho phép `forecastQuery` chạy cả khi `store.is_demo_mode === true` (dù `isPendingActivation === true`).
- `PosSyncPanel.tsx`: gắn `<KiotVietApiGuideModal />` để chủ tiệm xem lại hướng dẫn 4 bước ngay trong Cài đặt.

---

## 2. Trụ cột 2 — Trung tâm Thông báo trong ứng dụng (Header Bell)

### Thiết kế DB & Service
- **ORM Model `Notification` (`notifications`):** `id`, `user_id` (FK cascade), `store_id` (FK cascade nullable), `category` (`billing` | `pos_sync` | `support` | `system` | `onboarding`), `severity` (`info` | `success` | `warning` | `error`), `title`, `body`, `action_url` (chỉ chấp nhận path nội bộ bắt đầu bằng `/` và không bắt đầu bằng `//`), `dedupe_key`, `is_read`, `read_at`, `created_at`.
- **Service (`api/services/in_app_notifications.py`):**
  - `create_notification`: fail-soft trong savepoint `begin_nested()`, chống trùng theo `(user_id, dedupe_key)`.
  - `create_store_owner_notification`: tìm owner đang hoạt động của `store` và tạo thông báo.
  - `purge_old_notifications`: dọn thông báo > 90 ngày trong `PosSyncScheduler._loop()`.
- **7 Điểm phát sinh thông báo tự động:**
  1. `auth.py` (`verify_email`): chào mừng tài khoản mới (`/app/connect`).
  2. `billing_service.py` (`queue_payment_success_email`): xác nhận kích hoạt/gia hạn gói thành công (`/app/settings?section=billing`).
  3. `billing_service.py` (`queue_payment_failed_email`): cảnh báo đơn chuyển khoản VietQR cần kiểm tra.
  4. `billing_service.py` (`queue_refund_status_email`): cập nhật trạng thái hoàn tiền (`open` / `approved` / `refunded` / `rejected`).
  5. `billing_service.py` (`run_subscription_lifecycle_checks`): nhắc dùng thử còn 3/1 ngày, gói sắp hết hạn 7/3 ngày, hoặc vừa hết hạn.
  6. `pos_scheduler.py` (`run_due_scheduled_pos_syncs`): cảnh báo lỗi đồng bộ KiotViet ban đêm (`/app/settings?section=kiotviet`).
  7. `support.py` (`_send_admin_reply_notifications`): khi quản trị viên phản hồi ticket hỗ trợ (`/app/settings?section=support`).
- **Xóa tài khoản (`auth.py` `delete_account`):** dọn sạch thông báo thuộc store và user/staff bị xóa.

### API & UI
- **Router (`api/routers/notifications.py`):**
  - `GET /api/v1/notifications?unread_only=false&limit=20` → `{ unread_count, items }`
  - `POST /api/v1/notifications/{notification_id}/read` (rate-limit `60/60s` theo user)
  - `POST /api/v1/notifications/read-all` (rate-limit `20/60s` theo user)
- **UI (`NotificationBell.tsx` trong `AppShell.tsx`):** biểu tượng chuông ở header desktop & mobile, badge số chưa đọc, popover lọc `Tất cả` / `Chưa đọc`, poll 60s khi tab mở, bấm mục tự đánh dấu đã đọc + điều hướng.

---

## 3. Trụ cột 3 — Trung tâm Trợ giúp (`/help`)

- Trang công khai `HelpCenterPage.tsx` (dùng chung `PublicHeader` & `PublicFooter`), tìm kiếm FAQ tiếng Việt không dấu theo thời gian thực, 5 nhóm chủ đề (`kiotviet-api`, `orders`, `ai-security`, `billing`, `account`), nút mở thẳng `<KiotVietApiGuideModal />`, bảng xử lý lỗi 401/403/timeout/chưa có hóa đơn, và thẻ liên hệ động lấy từ `GET /api/v1/system/public-info` (**không bịa hotline/Zalo giả**).

---

## 4. Trụ cột 4 — Bộ trang Pháp lý (`/terms`, `/privacy`, `/refund-policy`) & Minh bạch AI (Lựa chọn A)

- **Lựa chọn A (đã chốt):** Giữ mặc định `ai_mask_cost = False` trên cửa hàng mới; giải thích rõ chế độ đọc dữ liệu tài chính + nút bật **Ẩn giá vốn** ngay trong `AccountPage.tsx` (mục Trợ lý AI), dẫn link sang `/privacy#ai-transparency`.
- **Cấu hình thông tin doanh nghiệp & liên hệ qua `.env` (`api/config.py` + `.env.example` + `GET /api/v1/system/public-info`):**
  - `SUPPORT_EMAIL` (mặc định `hotro@retailpilot.vn`), `SUPPORT_HOURS`, `SUPPORT_HOTLINE`, `SUPPORT_ZALO_URL`, `COMPANY_LEGAL_NAME`, `COMPANY_TAX_CODE`, `COMPANY_ADDRESS`.
  - Bất kỳ biến nào để trống (`""` / `None`) sẽ tự ẩn trên UI — tuyệt đối không bịa dữ liệu giả.
- **3 route công khai (`LegalPage.tsx`):** `/terms`, `/privacy` (có anchor `#ai-transparency`), `/refund-policy` (hiển thị động `refund_request_window_days` và `payment_order_ttl_minutes`).
- **Đồng bộ liên kết:** `PublicFooter.tsx` chuyển sang `<Link>` thật tới `/help`, `/terms`, `/privacy`, `/refund-policy`; `PricingPage.tsx`, `CheckoutPage.tsx`, `AccountPage.tsx`, `AppShell.tsx` (dropdown), và `LegalModal.tsx` dẫn đúng tới các trang đầy đủ này.
