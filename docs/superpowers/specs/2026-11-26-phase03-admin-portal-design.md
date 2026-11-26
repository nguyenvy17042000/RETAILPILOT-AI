# RetailPilot AI — Phase 03: Admin Portal & SaaS Platform Operations Design Specification

**Date:** 2026-11-26  
**Phase:** Commercial SaaS Phase 03 (P0 + P1 + P2 Admin Portal)  
**Architecture Style:** Modular Monolith — Companion FastAPI Routers + Sidebar `/admin?section=...` SPA Workspace  
**Depends On:** Phase 01 (`EmailLog`, `SecurityAuditLog`, `UserSession`, `email_service.py`, `email_templates.py`, `rate_limit.py`) & Phase 02 (`SubscriptionPlan`, `PaymentOrder`, `RefundRequest`, `AdminTransactionsTab`, `AdminBillingQueuePanel`)  
**Related Audit:** [commercial_saas_gap_audit.md](file:///C:/Users/Nguyen%20Nguyen/.gemini/antigravity/brain/41b6fa85-8433-472a-a200-30dd15502339/commercial_saas_gap_audit.md)

---

## 1. Context, Intent, Goals, Non-Goals & Anti-Goals

### 1.1 Intent & Why
Sau Phase 01 và Phase 02, `/admin` mới dừng ở bảng điều khiển 4 tab ngang ([AdminPage.tsx](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/web/src/pages/AdminPage.tsx)) phục vụ kích hoạt gói, quản lý người dùng và đối soát VietQR/hoàn tiền. Khi vận hành thương mại với 50–100+ cửa hàng, người vận hành không thể truy vấn trực tiếp database để:
- Theo dõi **MRR/ARR**, tăng trưởng doanh thu định kỳ, và hàng đợi **Cần xử lý**.
- Giám sát lỗi kết nối/đồng bộ **KiotViet** của từng cửa hàng và chạy đồng bộ lại lẻ từng shop (vì `api/routers/admin.py` hiện chưa đọc `PosConnection`).
- Xem bức tranh **AI Usage** thật (số lượt, token thực vs ước lượng, chi phí USD/VND ước tính, độ trễ).
- Quản trị danh mục gói cước (`SubscriptionPlan`), tiếp nhận & xử lý **yêu cầu hỗ trợ khách hàng**, phát **thông báo bảo trì/cập nhật hệ thống**, bật/tắt **Feature Flags**, kiểm tra **System Health** (DB, scheduler heartbeat, hàng đợi email lỗi), và chẩn đoán sự cố cửa hàng **chỉ-đọc có lý do & nhật ký kiểm toán**.

Phase 03 nâng cấp `/admin` thành **Admin Portal 10 module hoàn chỉnh** theo wireframe đã thống nhất mà vẫn **tách biệt tuyệt đối khỏi giao diện khách hàng** và bảo toàn 100% logic Phase 01–02.

### 1.2 User-Approved Decisions (Locked)
1. **Kiến trúc (Phương án A):** Giữ nguyên toàn bộ API chạy ổn định ở `api/routers/admin.py` (chỉ vá bug `active_paid_stores` đếm lẫn VIP, bổ sung MRR/ARR + tóm tắt KiotViet/hàng đợi vào `/admin/overview`, bổ sung metadata vào `/admin/users`, thêm filter `q` ở `/admin/audit-logs`, và gắn rate limit vào `/admin/*`). Toàn bộ phần mới tách thành 3 companion router (`admin_ops.py`, `admin_platform.py`, `support.py`). Giao diện `/admin` chuyển sang Sidebar 10 mục dùng query `?section=...` và tái sử dụng nguyên các tab Phase 02 (`AdminTransactionsTab`, `AdminBillingQueuePanel`).
2. **Quản lý Hỗ trợ khách hàng (`Support Tickets`):** Triển khai backend + màn Admin triage ở Phase 03, đồng thời gắn section gửi & theo dõi yêu cầu hỗ trợ gọn trong `AccountPage.tsx` (`?section=support`) để khách hàng sử dụng được ngay (Phase 05 Help Center sẽ tái sử dụng chính API và component này).
3. **Truy cập hỗ trợ có lý do (Scoped Support Access):** Triển khai **Read-Only Store Diagnostics** ngay trong `/admin` (bắt buộc nhập `reason >= 10` ký tự, tự động ghi `AdminAuditLog`). **Không** xây cơ chế impersonation đăng nhập thay phiên khách hàng.
4. **Feature Flags (P2):** Triển khai bảng `feature_flags` nhẹ, màn bật/tắt theo toàn hệ thống / theo gói / theo danh sách cửa hàng trong tab Cấu hình của `/admin`, và thực thi ở các điểm chốt backend.

### 1.3 Goals (In Scope for Phase 03)
1. **Admin Overview Analytics & Bugfix #6 (P0/P1):** Tách `vip_stores` khỏi `active_paid_stores`; tính `mrr_vnd` & `arr_vnd` theo catalog gói; hiển thị biểu đồ doanh thu thực thu & cửa hàng mới theo tháng (`months=6|12`) cùng thẻ **Cần xử lý** (Chờ duyệt QR, Hoàn tiền mở, Lỗi KiotViet, Ticket hỗ trợ mở).
2. **Sửa bảo mật & nâng cấp User / Store Management (P0):**
   - Áp dụng sliding-window rate limiting cho toàn bộ `/api/v1/admin/*` tại `get_admin_actor()` / `require_admin_key()` (chặn brute-force `X-Admin-Key` và quá tải thao tác đọc/ghi).
   - Bổ sung trên danh sách người dùng: `email_verified`, `locked_until`, `active_sessions_count`, và nút thu hồi toàn bộ phiên đăng nhập (`POST /api/v1/admin/users/{user_id}/revoke-sessions`).
   - Bổ sung tóm tắt trạng thái KiotViet trên danh sách cửa hàng + ngăn kéo **Chẩn đoán cửa hàng (chỉ-đọc, yêu cầu lý do + Audit Log)**.
3. **Quản trị Gói dịch vụ (`SubscriptionPlan` — P0/P1, User Decision):** Admin xem và chỉnh sửa cấu hình **4 gói chuẩn hiện có** (`trial`, `starter_monthly`, `starter_yearly`, `vip`: tên, mô tả, giá VND, `ai_quota_monthly`, `features_json`, `is_public`), đồng bộ toàn bộ nơi đọc giá & hạn mức AI (`_compute_monthly_quota`, `_resolve_effective_ai_quota`, `GET /subscription/vietqr`, `AccountPage`, `PricingPage`) sang đọc trực tiếp từ `subscription_plans` (thay vì hardcode `.env` hoặc con số cố định). Không mở tạo mã gói tự do mới ở Phase 03 để giữ nguyên hợp đồng 4 gói Phase 02.
4. **Giám sát kết nối KiotViet & Sync thủ công theo cửa hàng (P0):** Liệt kê toàn bộ cửa hàng kèm trạng thái `PosConnection` (`healthy | failed | stale | never_synced | disconnected`), nguyên nhân lỗi gần nhất (đã che bí mật), số chi nhánh/NCC cache, và nút kích hoạt đồng bộ lẻ `POST /api/v1/admin/kiotviet/{store_id}/sync`.
5. **Báo cáo AI Usage & Token Telemetry thực (P1):** Bổ sung cột `prompt_tokens`, `completion_tokens`, `token_source`, `model_name` trên `copilot_audit_logs`; thu thập `usage` thật khi LLM trả về (OpenAI-compatible / Gemini); màn `/admin?section=ai` thống kê lượt gọi, bị chặn, token thực vs ước lượng, chi phí USD/VND ước tính, độ trễ trung bình, chuỗi ngày và top cửa hàng dùng nhiều nhất.
6. **Support Tickets (Backend + Admin Triage + Customer Self-Serve — P1):** Tạo `support_tickets` & `support_ticket_messages`, hỗ trợ ghi chú nội bộ (`is_internal=True`), gửi email `support_ticket_reply` khi Admin phản hồi công khai, và section `?section=support` trong `AccountPage.tsx` (kèm liên kết từ menu tài khoản `AppShell.tsx`).
7. **Nhật ký hệ thống gộp & Giám sát sức khỏe nền tảng (P0/P1):**
   - Xem được 3 luồng nhật ký tại `/admin?section=logs`: `AdminAuditLog` (bổ sung tìm kiếm từ khóa `q`), `SecurityAuditLog`, và `EmailLog` (ẩn hoàn toàn nội dung email/OTP, cho phép **Gửi lại** các email thông thường bị lỗi qua `_deliver_email_log_row`).
   - `GET /api/v1/admin/system/health`: kiểm tra sống DB (ping + latency ms), heartbeat & lượt chạy cuối của `PosSyncScheduler`, hàng đợi `EmailLog`, tóm tắt lỗi KiotViet, và probe Cloudflare Edge Worker khi cần.
8. **Thông báo hệ thống (`SystemAnnouncement`) & `FeatureFlag` (P1/P2):**
   - CRUD `system_announcements` + endpoint công khai/theo ngữ cảnh `GET /api/v1/system/announcements/active` hiển thị banner trên `AppShell.tsx` (cho phép tắt tạm nếu `is_dismissible=True`).
   - Seed 5 `feature_flags` chuẩn, CRUD toggle UI ở `/admin?section=config`, endpoint `GET /api/v1/system/features` cho app khách hàng, và helper `is_feature_enabled()` thực thi ở backend.

### 1.4 Non-Goals (Deferred to Phase 04 & Phase 05)
- **Tạo gói tuỳ biến ngoài 4 gói chuẩn (`POST /api/v1/admin/plans`) & đa gói tuỳ ý trên Checkout:** Theo lựa chọn chốt phạm vi Phase 03 của bạn, giữ nguyên 4 mã gói chuẩn (`trial`, `starter_monthly`, `starter_yearly`, `vip`) trên toàn bộ schema/checkout Phase 02; nếu sau này cần phát hành gói mới (VD: gói quý/chuỗi nhiều chi nhánh) sẽ mở ở giai đoạn riêng.
- **Phase 04 (Security & Production Operations):** Redis distributed rate limiter, Sentry SDK, backup tự động lên Cloudflare R2, structured JSON logging toàn cục, CI/CD GitHub Actions, hardening CSRF/CSP production, hoặc build/restart production (`web/dist`, `:8000`, `retailpilot.db`).
- **Phase 05 (Customer Success & Legal):** Trang `/help`, `/terms`, `/privacy`, `/refund-policy`, Welcome Screen + Onboarding Checklist + Sample Data Mode, Notification Center hình chuông trên header (`notifications` table), xuất ZIP toàn bộ dữ liệu cửa hàng. *(Phase 03 chỉ gắn tối thiểu `<SystemAnnouncementBanner />` trong `AppShell.tsx` và section `?section=support` trong `AccountPage.tsx`.)*

### 1.5 Anti-Goals (Strict Invariants)
- **Tuyệt đối không lộ bí mật hoặc PII nhạy cảm sang Admin:** Không endpoint/UI Admin nào được trả về `User.password_hash`, OTP thô/hash, `UserSession` token, `PosConnection.encrypted_credentials`, KiotViet `client_secret`, nội dung `EmailLog.body_text`/`body_html`, hay nội dung câu hỏi chat thô (`CopilotAuditLog.question`) & dữ liệu hóa đơn/SKU chi tiết trong Diagnostics.
- **Không tính lẫn `vip` vào `active_paid_stores` hoặc MRR:** Gói `vip` là miễn phí/đặc quyền vận hành — chỉ các cửa hàng `status == "active"` và `plan_code != "vip"` (hoặc có `price_vnd > 0`) mới được tính vào `active_paid_stores` và `mrr_vnd`.
- **Không phá vỡ gói lõi & hợp đồng Phase 01–02:** Không xóa/đổi `plan_code` của `trial`, `starter_monthly`, `starter_yearly`, `vip`; giữ nguyên schema backward-compatible cho các field đã có của `AdminOverviewOut`, `AdminStoreRowOut`, `AdminUserRowOut`.
- **Không tự tạo thông tin liên hệ giả:** Không hardcode số điện thoại hotline hay Zalo ID giả trong giao diện Admin hay Support.

---

## 2. Approaches Considered & Architecture Decision

| Phương án | Mô tả | Ưu điểm | Nhược điểm | Kết quả |
| --- | --- | --- | --- | --- |
| **Phương án A: Companion Routers + Admin Sidebar `/admin?section=...`** | Giữ ổn định `api/routers/admin.py` (vá nhẹ overview/users/audit), tách code mới vào `admin_ops.py`, `admin_platform.py`, `support.py`; nâng cấp `AdminPage.tsx` sang sidebar 10 mục tái sử dụng component Phase 02. | Không xáo trộn code Phase 01–02; tránh phình `admin.py` (>4.200 dòng); chia task song song không đụng file. | Thêm 3 file router + 2 service helper mới cần mount ở `api/main.py`. | **ĐƯỢC CHỌN** |
| Phương án B: Nhồi vào `admin.py` + sub-tab | Thêm ~20 endpoint mới thẳng vào `api/routers/admin.py` (hiện đã 2.367 dòng) và giấu các module mới làm sub-tab trong 4 tab cũ. | Không tạo router mới. | File >4.200 dòng khó bảo trì, dễ conflict khi parallel, UI không khớp wireframe sidebar 10 mục. | Từ chối |
| Phương án C: Tách package `api/routers/admin/` + nested React routes | Xé toàn bộ `admin.py` cũ sang 7 file mới và đổi route sang `/admin/overview`, `/admin/stores/:id`... | Cấu trúc URL sâu hơn. | Phải di dời toàn bộ code Phase 01–02 đang ổn định, rủi ro hồi quy lớn trong khi chưa chạy bộ test đầy đủ. | Từ chối |

---

## 3. Database Schema & Additive Migrations

Toàn bộ thay đổi ORM khai báo trong [api/models.py](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/api/models.py) và chạy migration an toàn cho cả SQLite WAL lẫn PostgreSQL trong `init_db()` tại [api/db.py](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/api/db.py).

### 3.1 Bảng mới

#### 1. `support_tickets` (`SupportTicket`)
| Cột | Kiểu & Ràng buộc | Mô tả |
| --- | --- | --- |
| `id` | `Integer`, PK, autoincrement | Khóa chính |
| `ticket_code` | `String(24)`, unique, index, not null | Mã công khai dạng `TK-YYMMDD-XXXX` (bảng chữ cái không nhầm lẫn như `generate_order_code`) |
| `store_id` | `Integer`, FK `stores.id` (`ondelete="CASCADE"`), index, not null | Cửa hàng gửi yêu cầu |
| `user_id` | `Integer`, FK `users.id` (`ondelete="SET NULL"`), index, nullable | Người tạo ticket |
| `category` | `String(32)`, not null, default `"other"` | `kiotviet_sync \| billing \| forecast_order \| ai_copilot \| account \| bug \| other` |
| `priority` | `String(16)`, not null, default `"normal"` | `low \| normal \| high \| urgent` |
| `status` | `String(24)`, index, not null, default `"open"` | `open \| in_progress \| waiting_customer \| resolved \| closed` |
| `subject` | `String(200)`, not null | Tiêu đề ngắn |
| `description` | `Text`, not null | Mô tả chi tiết vấn đề ban đầu |
| `assigned_admin` | `String(255)`, nullable | Email/định danh Admin đang phụ trách |
| `last_customer_reply_at` | `TZDateTime`, nullable | Mốc phản hồi gần nhất từ khách |
| `last_admin_reply_at` | `TZDateTime`, nullable | Mốc phản hồi công khai gần nhất từ Admin |
| `resolved_at` | `TZDateTime`, nullable | Mốc đánh dấu `resolved` |
| `closed_at` | `TZDateTime`, nullable | Mốc đóng vĩnh viễn `closed` |
| `created_at` | `TZDateTime`, index, not null | `utcnow` |
| `updated_at` | `TZDateTime`, not null, `onupdate=utcnow` | Thời điểm cập nhật cuối |

- Quan hệ trên `Store`: `support_tickets: Mapped[list["SupportTicket"]] = relationship(back_populates="store", cascade="all, delete-orphan")`.

#### 2. `support_ticket_messages` (`SupportTicketMessage`)
| Cột | Kiểu & Ràng buộc | Mô tả |
| --- | --- | --- |
| `id` | `Integer`, PK, autoincrement | Khóa chính |
| `ticket_id` | `Integer`, FK `support_tickets.id` (`ondelete="CASCADE"`), index, not null | Ticket cha |
| `sender_role` | `String(16)`, not null | `customer \| admin \| system` |
| `sender_user_id` | `Integer`, FK `users.id` (`ondelete="SET NULL"`), nullable | User gửi (nếu có) |
| `sender_label` | `String(255)`, not null | Tên hiển thị an toàn (VD: tên chủ tiệm hoặc `"Quản trị viên RetailPilot"`) |
| `body` | `Text`, not null | Nội dung trao đổi |
| `is_internal` | `Boolean`, not null, default `False` | `True` = ghi chú nội bộ Admin (tuyệt đối ẩn khỏi API khách hàng) |
| `created_at` | `TZDateTime`, index, not null | `utcnow` |

#### 3. `system_announcements` (`SystemAnnouncement`)
| Cột | Kiểu & Ràng buộc | Mô tả |
| --- | --- | --- |
| `id` | `Integer`, PK, autoincrement | Khóa chính |
| `title` | `String(160)`, not null | Tiêu đề ngắn gọn (VD: *"Bảo trì định kỳ đồng bộ KiotViet"*) |
| `message` | `Text`, not null | Nội dung hiển thị trên banner |
| `severity` | `String(16)`, not null, default `"info"` | `info \| warning \| maintenance \| success` |
| `audience` | `String(32)`, not null, default `"authenticated"` | `all \| authenticated \| trial \| paid \| expired` |
| `cta_label` | `String(80)`, nullable | Nhãn nút hành động tuỳ chọn |
| `cta_url` | `String(255)`, nullable | Link tương đối `/app/...` hoặc `https://...` (chặn `javascript:`/`data:`) |
| `is_dismissible` | `Boolean`, not null, default `True` | Cho phép người dùng đóng tạm banner trên trình duyệt |
| `is_active` | `Boolean`, index, not null, default `True` | Bật/tắt thủ công |
| `starts_at` | `TZDateTime`, index, nullable | Bắt đầu hiệu lực (`None` = hiệu lực ngay) |
| `ends_at` | `TZDateTime`, index, nullable | Hết hiệu lực (`None` = không tự tắt) |
| `created_by` | `String(255)`, not null | Admin tạo |
| `created_at` | `TZDateTime`, not null | `utcnow` |
| `updated_at` | `TZDateTime`, not null, `onupdate=utcnow` | `utcnow` |

#### 4. `feature_flags` (`FeatureFlag`)
| Cột | Kiểu & Ràng buộc | Mô tả |
| --- | --- | --- |
| `flag_key` | `String(64)`, PK | Mã khóa cố định (VD: `ai_cloud_copilot`) |
| `name` | `String(128)`, not null | Tên hiển thị tiếng Việt |
| `description` | `Text`, not null, default `""` | Mô tả tác dụng & phạm vi ảnh hưởng |
| `is_enabled` | `Boolean`, not null, default `True` | Công tắc tổng |
| `rollout_mode` | `String(24)`, not null, default `"all"` | `all \| plans \| stores \| off` |
| `allowed_plans_json` | `JSON`, not null, default `list` | Danh sách `plan_code` được bật khi `rollout_mode == "plans"` |
| `allowed_store_ids_json` | `JSON`, not null, default `list` | Danh sách `store_id` ưu tiên bật (hoặc danh sách whitelist khi `rollout_mode == "stores"`) |
| `blocked_store_ids_json` | `JSON`, not null, default `list` | Danh sách `store_id` bị tắt cưỡng bức (ưu tiên chặn cao hơn whitelist) |
| `updated_by` | `String(255)`, not null, default `"system"` | Admin cập nhật gần nhất |
| `updated_at` | `TZDateTime`, not null, `onupdate=utcnow` | `utcnow` |

- **5 Feature Flags mặc định seed idempotent khi khởi động (`seed_default_feature_flags`):**
  1. `ai_cloud_copilot`: *"Trợ lý AI đám mây (LLM)"* (`is_enabled=True, rollout_mode="all"`)
  2. `morning_digest`: *"Bản tin nhập hàng buổi sáng"* (`is_enabled=True, rollout_mode="all"`)
  3. `kiotviet_po_push`: *"Đẩy phiếu nhập tạm lên KiotViet"* (`is_enabled=True, rollout_mode="all"`)
  4. `self_serve_refunds`: *"Khách hàng tự gửi yêu cầu hoàn tiền"* (`is_enabled=True, rollout_mode="all"`)
  5. `support_tickets`: *"Gửi yêu cầu hỗ trợ trong ứng dụng"* (`is_enabled=True, rollout_mode="all"`)

#### 5. `system_heartbeats` (`SystemHeartbeat`) *(Architect Call — phục vụ Docker multi-container production)*
| Cột | Kiểu & Ràng buộc | Mô tả |
| --- | --- | --- |
| `service_name` | `String(64)`, PK | Tên tiến trình nền (VD: `"pos_scheduler"`) |
| `status` | `String(24)`, not null, default `"idle"` | `running \| idle \| error` |
| `poll_interval_seconds` | `Integer`, not null, default `300` | Chu kỳ tick |
| `last_tick_at` | `TZDateTime`, nullable | Thời điểm hoàn thành tick gần nhất |
| `last_tick_duration_ms` | `Integer`, not null, default `0` | Thời gian xử lý 1 tick (ms) |
| `last_tick_summary_json` | `JSON`, not null, default `dict` | Tóm tắt số sync/digest/email/lifecycle gần nhất |
| `last_tick_error` | `Text`, nullable | Lỗi gần nhất (đã che bí mật, tối đa 500 ký tự) |
| `updated_at` | `TZDateTime`, not null, `onupdate=utcnow` | `utcnow` |

*(Lý do bổ sung bảng DB: trong `docker-compose.prod.yml`, container `app` đặt `POS_SYNC_SCHEDULER_ENABLED="false"` còn `scheduler` chạy trong container riêng biệt (`python -m api.services.pos_scheduler`), nên biến nhớ in-memory trên `app.state.pos_scheduler` sẽ luôn mù trong production nếu không lưu heartbeat xuống DB.)*

### 3.2 Mở rộng cột (`_ensure_columns` trong `api/db.py`)
Bổ sung an toàn 4 cột vào **`copilot_audit_logs` (`CopilotAuditLog`)**:
- `prompt_tokens` (`Integer`, nullable) — số prompt tokens thực do LLM trả về (cộng dồn qua các vòng tool-calling & tổng hợp cuối).
- `completion_tokens` (`Integer`, nullable) — số completion tokens thực do LLM trả về.
- `token_source` (`String(16)`, not null, default `"none"`) — `"actual" | "estimated" | "none"`. *(Architect Call: đặt DB default là `"none"`, đồng thời truyền rõ `token_source="none"` ở mọi nhánh ghi `CopilotAuditLog` bị chặn rate-limit/quota trong `api/routers/copilot.py:920-962` để không đếm nhầm sang `"estimated"`.)*
- `model_name` (`String(128)`, nullable) — model LLM thực tế được gọi (rỗng nếu chỉ chạy cục bộ `"internal"`).

### 3.3 Bổ sung Email Template & Config (`api/config.py`, `api/services/email_templates.py`)
1. **`api/config.py` (`Settings` + `from_env`):**
   - `admin_rate_limit_read_per_min: int = 120` (`ADMIN_RATE_LIMIT_READ_PER_MIN`)
   - `admin_rate_limit_write_per_min: int = 40` (`ADMIN_RATE_LIMIT_WRITE_PER_MIN`)
   - `ai_input_cost_per_1m_usd: float = 0.59` (`AI_INPUT_COST_PER_1M_USD` — dùng cho quy chiếu Llama 3.3 70B / model mặc định, không cần call API giá bên ngoài)
   - `ai_output_cost_per_1m_usd: float = 0.79` (`AI_OUTPUT_COST_PER_1M_USD`)
   - `usd_to_vnd_rate: int = 25_500` (`USD_TO_VND_RATE`)
2. **`api/services/email_templates.py`:**
   - Thêm template `"support_ticket_reply"` vào `SUPPORTED_LIFECYCLE_EMAIL_TYPES` (nâng tổng lên **15 templates**).
   - Params hỗ trợ: `recipient_name`, `store_name`, `ticket_code`, `subject`, `reply_preview` (được HTML-escape & cắt gọn tối đa 360 ký tự, không lộ ghi chú nội bộ), `status_label`, `action_url` (`/app/settings?section=support`).

---

## 4. Business Rules, Metrics, Security & Feature Enforcement

### 4.1 Sửa thống kê Overview, Tách VIP & Công thức MRR/ARR
Tại [api/routers/admin.py](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/api/routers/admin.py) (`get_admin_overview`) và `admin_ops.py` (`get_admin_dashboard_analytics`):
1. **Sửa lỗi #6 (`active_paid_stores` vs `vip_stores`):**
   - `eff_status == "pending_activation"` → `pending_activation_stores += 1`
   - `eff_status == "trialing"` → `trialing_n += 1`
   - `eff_status == "active"`:
     - Nếu `plan_code == "vip"` → **`vip_n += 1`** (KHÔNG cộng vào `active_paid_n`)
     - Ngược lại → **`active_paid_n += 1`**
   - Khác (`expired`) → `expired_n += 1`
2. **Tính `mrr_vnd` và `arr_vnd`:**
   - Tra bảng `SubscriptionPlan` đang tồn tại (`plans_by_code`), fallback về `Settings` nếu thiếu.
   - Chỉ duyệt các cửa hàng có `eff_status == "active"` và `plan_code != "vip"`:
     - Nếu `plan.price_vnd <= 0` → `0`.
     - Nếu `plan.billing_cycle == "monthly"` hoặc `plan.plan_code == "starter_monthly"` → `int(plan.price_vnd)`.
     - Nếu `plan.billing_cycle == "yearly"` hoặc `plan.plan_code == "starter_yearly"` → `round(plan.price_vnd / 12)`.
     - Gói tuỳ biến có phí khác (`period_days > 0`) → `round(plan.price_vnd * 30 / plan.period_days)`.
   - `mrr_vnd` = tổng giá trị quy đổi tháng trên các cửa hàng trả phí đang hoạt động; `arr_vnd = mrr_vnd * 12`.
3. **Biểu đồ chuỗi thời gian (`GET /api/v1/admin/analytics/dashboard?months=6`):**
   - Hỗ trợ `months` từ `3` đến `12` (mặc định `6`), tính theo **múi giờ Việt Nam (`UTC+7`)**.
   - Mỗi điểm tháng (`YYYY-MM`, label `T{MM}/{YYYY}`) gồm:
     - `collected_revenue_vnd`: tổng `PaymentTransaction.amount_vnd` với `status == "applied"` trong tháng đó (doanh thu thực thu, tách biệt với MRR).
     - `new_stores`: số `Store` hợp lệ (`owner.deleted_at is None`) tạo mới trong tháng đó.
     - `paid_transactions`: số giao dịch `"applied"` trong tháng đó.
   - Hàng đợi **Cần xử lý (`action_queue`)**:
     - `pending_payment_orders`: số `PaymentOrder.status == "awaiting_review"` + số `Subscription.upgrade_request_note` legacy không nằm trong `awaiting_review`.
     - `unreconciled_transactions`: số `PaymentTransaction.status in ("unmatched", "ignored_underpaid", "needs_review")`.
     - `open_refund_requests`: số `RefundRequest.status in ("open", "approved")`.
     - `kiotviet_error_stores`: số cửa hàng có `PosConnection.last_sync_status == "failed"` (trên owner chưa xóa).
     - `open_support_tickets`: số `SupportTicket.status in ("open", "in_progress")`.

### 4.2 Admin Rate Limiting (`api/auth.py` & `api/services/rate_limit.py`) *(Architect Call)*
- **Khử lặp dependency (`get_admin_actor` / `require_admin_key`):** Hiện `admin.py` gắn `Depends(require_admin_key)` ở cấp router đồng thời một số endpoint gắn `Depends(get_admin_actor)`, làm hàm chạy 2 lần mỗi request. Đưa `require_admin_key` phụ thuộc trực tiếp vào `actor: tuple[int | None, str] = Depends(get_admin_actor)` (hoặc cache cờ `request.state.admin_rl_checked = True`) để mỗi HTTP request chỉ xác thực & đếm rate-limit **đúng 1 lần**.
- **Chặn brute-force `X-Admin-Key` trước khi so sánh khóa:** Bổ sung helper chỉ-đọc `is_limited(...)` trên `SlidingWindowRateLimiter`. Trong `get_admin_actor()`, kiểm tra `is_limited(bucket="admin_auth_fail", subject=ip, limit=20, window_seconds=60)` **trước** khi kiểm tra token/`X-Admin-Key` (nếu đã chạm ngưỡng 20 lần sai trong 60s → chặn sớm `HTTP 429` kèm `Retry-After`). Khi xác thực sai (`403`), ghi nhận hit vào `"admin_auth_fail"`.
- **Rate limit đọc/ghi sau khi xác thực:** Phân biệt method `GET/HEAD` (`bucket="admin_read"`, `settings.admin_rate_limit_read_per_min`, default `120/phút`) vs `POST/PUT/PATCH/DELETE` (`bucket="admin_write"`, `settings.admin_rate_limit_write_per_min`, default `40/phút`) qua `enforce_rate_limit()` (tuân thủ `settings.auth_rate_limit_enabled`).
- Không áp dụng giới hạn chặn admin lên `GET /api/v1/system/announcements/active` và `GET /api/v1/system/features`.

### 4.3 Giám sát KiotViet & Đồng bộ lẻ theo cửa hàng
- **Phân loại sức khỏe đồng bộ từng cửa hàng (`_classify_pos_health(store, conn, now)`):**
  - `disconnected`: không có `PosConnection` hoặc (`not conn.use_test_mode` và không có `encrypted_credentials`).
  - `failed`: `conn.last_sync_status == "failed"`.
  - `never_synced`: đã kết nối nhưng `conn.last_synced_at is None` và `last_sync_status != "running"`.
  - `stale`: `conn.last_synced_at < now - timedelta(hours=36)` (quá 36 giờ chưa đồng bộ mới dù đang kết nối).
  - `healthy`: đồng bộ thành công gần đây (`ready` hoặc đang chạy).
- **Bảo mật dữ liệu kết nối:** Tuyệt đối **không** đọc/giải mã `encrypted_credentials` trong danh sách hiển thị; chỉ trả `retailer_name`, `branch_id`, `branch_name`, `use_test_mode`, `auto_sync_enabled`, `sync_hour_vn`, `last_synced_at`, `last_sync_status`, `last_sync_message` (cắt gọn tối đa 500 ký tự), số `branches_count`, số `suppliers_count`, `sync_health`, `subscription_status`.
- **Chạy đồng bộ lẻ (`POST /api/v1/admin/kiotviet/{store_id}/sync`):**
  - Kiểm tra `store` tồn tại và owner chưa `deleted_at`.
  - Kiểm tra có `PosConnection` và nếu `not conn.use_test_mode` phải có `encrypted_credentials`.
  - Gọi trực tiếp `execute_store_pos_sync(db=db, settings=settings, store=store, conn=conn, force_full_backfill=payload.force_full_backfill, trigger_source="admin_manual")` trong [pos_scheduler.py](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/api/services/pos_scheduler.py).
  - Bắt `PosSyncAlreadyRunningError` → trả `HTTP 409 Conflict` (*"Cửa hàng này đang có tiến trình đồng bộ khác đang chạy."*).
  - Bắt `PosSyncExecutionError` → ghi `AdminAuditLog("kiotviet.manual_sync", details={"ok": False, ...})` rồi trả `HTTP 502` với thông báo thân thiện (không lộ stack trace/credential). Thành công ghi `AdminAuditLog("kiotviet.manual_sync", details={"ok": True, ...})`.

### 4.4 Thu thập Token thực & Báo cáo Chi phí AI (`copilot_agent.py` + `copilot_service.py` + `worker.js` + `admin_ops.py`) *(Architect Call)*
1. **Ghi nhận token thực trên đường chạy chính v3 (`api/services/copilot_agent.py`) & dự phòng v2 (`api/services/copilot_service.py`):**
   - Trong `api/services/copilot_agent.py`:
     - Nâng cấp `_stream_openai_chat_completion()` (truyền thêm `"stream_options": {"include_usage": True}` nếu cổng tương thích OpenAI hỗ trợ), đọc chunk cuối có `"usage"` & `"model"`; nâng cấp vòng lặp công cụ OpenAI (`MAX_AGENT_TOOL_ROUNDS = 5`) và nhánh Gemini `_call_gemini_tool_chat()` (đọc `data.get("usageMetadata")` gồm `promptTokenCount`, `candidatesTokenCount` và `modelVersion`) để cộng dồn `prompt_tokens`, `completion_tokens`, `model_name` xuyên suốt tối đa 5 vòng tool-calling + bước tổng hợp trong `run_copilot_agent_stream()` và `run_copilot_agent()`.
     - Đồng bộ cập nhật `cloudflare/worker.js` (`createWorkersAiToOpenAiSseStream`) để chuyển tiếp `usage` nếu Workers AI trả về.
     - Nếu có các vòng Cloud AI chạy trước khi fallback nội bộ (do lỗi cổng LLM), vẫn ghi nhận `prompt_tokens`/`completion_tokens` đã tiêu thụ thật với `token_source = "actual"` dù `used_cloud_llm = False` để hạch toán chi phí chính xác.
   - Giữ cập nhật song song trong `_call_openai_tool_chat()` & `ask_grocery_copilot()` ở `api/services/copilot_service.py` cho luồng tương thích v2/fallback.
   - Bổ sung 4 trường optional trên `CopilotAskResponse` (`api/schemas.py`) và payload sự kiện `done`/`meta` của `/ask/stream`: `prompt_tokens`, `completion_tokens`, `token_source`, `model_name`, để `_persist_copilot_turn()` (`api/routers/copilot.py:1044`) lưu đầy đủ vào `CopilotAuditLog`.
   - Trong `api/routers/copilot.py`:
     - Nhánh bị chặn ở `_prepare_copilot_turn()` (`:920-962`): đặt rõ `token_source = "none"`, `estimated_tokens = 0`.
     - Nhánh hủy stream giữa chừng (`:1253`): kiểm tra `is_feature_enabled("ai_cloud_copilot")` trước khi suy luận `used_cloud_llm`.
     - Trong `_persist_copilot_turn()`: nếu `prompt_tokens + completion_tokens > 0` → `token_source = "actual"` & `estimated_tokens = prompt_tokens + completion_tokens`; ngược lại nếu `used_cloud_llm` → `token_source = "estimated"` & giữ công thức `(len(question) + len(answer_text)) // 3`; ngược lại (`internal`) → `token_source = "none"`, `estimated_tokens = 0`.
2. **Tính chi phí ước tính tại `GET /api/v1/admin/ai-usage?days=30`:**
   - Nếu dòng log có `prompt_tokens` & `completion_tokens`: `cost_usd = (prompt_tokens / 1e6) * ai_input_cost_per_1m_usd + (completion_tokens / 1e6) * ai_output_cost_per_1m_usd`.
   - Nếu chỉ có `estimated_tokens > 0` (`token_source == "estimated"`): giả định tỉ trọng mặc định 70% input / 30% output để ước lượng và gắn cờ rõ `"estimated"`.
   - Trả về: tổng lượt hỏi, lượt hợp lệ, lượt bị chặn, lượt dùng cloud vs cục bộ, tổng `actual_tokens`, tổng `estimated_fallback_tokens`, `estimated_cost_usd`, `estimated_cost_vnd`, `avg_latency_ms`, chuỗi theo ngày (`days`), top 10 cửa hàng theo mức tiêu thụ AI, và phân bố `denied_reason`. **Không** trả văn bản câu hỏi thô (`question`) của khách hàng.

### 4.5 Read-Only Store Diagnostics (`POST /api/v1/admin/stores/{store_id}/diagnostics`)
- Yêu cầu body `{ "reason": str }` dài `10..500` ký tự (strip khoảng trắng thừa). Trả `422` nếu thiếu lý do hợp lệ.
- Bắt buộc ghi `AdminAuditLog(action="store.diagnostics_view", target_type="store", target_id=store.id, target_label=store.name, details={"reason": cleaned_reason})` ngay khi xem.
- Trả về **chỉ thông tin chẩn đoán kỹ thuật & tổng hợp** (tuyệt đối không lộ `encrypted_credentials`, mật khẩu, câu hỏi AI thô hay danh sách hóa đơn/SKU):
  - Thông tin cửa hàng & chủ sở hữu (`name`, `business_type`, `pos_source`, `is_demo_mode`, `default_budget_vnd`, `default_horizon_days`, `ai_cloud_enabled`, `ai_mask_cost`, `morning_digest_enabled`, `morning_digest_hour_vn`).
  - Trạng thái gói cước & hạn mức AI (`SubscriptionOut` + `ai_calls_this_month`, `blocked_ai_calls_this_month`).
  - Trạng thái KiotViet chi tiết **đã làm sạch** (`sync_health`, `retailer_name`, `branch_name`, `last_synced_at`, `last_sync_status`, `last_sync_message`, `branches_count`, `suppliers_count`, và bản tóm tắt `sync_diagnostics_summary` — **loại bỏ** các mảng SKU thô `skipped_missing_cost_skus` / `skipped_unsold_skus`, chỉ trả số lượng đếm & cảnh báo tổng hợp nhằm giữ đúng Anti-Goal §1.5).
  - 5 `DatasetUpload` gần nhất (chỉ `id`, `pos_source`, `is_demo`, `status`, `branch`, `stock_date`, `has_terms_file`, `warnings_count`, `reconciliation_issues_count`, `created_at`).
  - 5 `PurchaseOrder` gần nhất (chỉ `id`, `status`, `horizon_days`, `budget_vnd`, `total_cost_vnd`, `item_count`, `created_at`).
  - Số liệu Copilot tháng này (`total_calls`, `blocked_calls`, `last_call_at`, `intent_counts`, `denied_reasons` — **không có `question`**).
  - Các `PaymentOrder`, `RefundRequest`, `SupportTicket` và `EmailLog` lỗi (chỉ metadata, **không có `body_text`**) gần nhất của cửa hàng đó.

### 4.6 Support Tickets State Machine, Staff Replies & Account Deletion (`api/routers/support.py`, `api/routers/auth.py`)
1. **Mã ticket:** `TK-{YYMMDD}-{4_RANDOM}` (VD: `TK-261126-K9M2`).
2. **Quyền truy cập khách hàng:** Yêu cầu `get_current_verified_user` + `get_current_store`. Cho phép **cả `expired` và `pending_activation`** gửi/xem ticket của cửa hàng mình (khách hàng hết hạn hoặc đang kẹt kết nối KiotViet vẫn phải kêu hỗ trợ được!). Cả `owner` và `staff` thuộc cửa hàng đều xem/gửi được ticket của store đó (chỉ xem được các tin nhắn `is_internal == False`).
3. **Chuyển trạng thái & Phản hồi:**
   - Tạo ticket mới (`POST /api/v1/support/tickets`): rate-limit (tối đa 5 ticket/10 phút theo store+IP), kiểm tra `is_feature_enabled("support_tickets")` → `403` nếu Admin đang tắt tính năng. Trạng thái khởi tạo `status="open"`, tạo luôn `SupportTicketMessage` đầu tiên từ `description`.
   - Khách hàng trả lời (`POST /api/v1/support/tickets/{ticket_code}/reply`): chặn `HTTP 409` nếu `status == "closed"`; cập nhật `last_customer_reply_at = now`; nếu ticket đang `"waiting_customer"` hoặc `"resolved"` tự động mở lại `"open"` (`resolved_at = None`).
   - Admin trả lời (`POST /api/v1/admin/support/tickets/{ticket_code}/reply`): hỗ trợ `is_internal: bool = False`.
     - Nếu `is_internal == True`: chỉ lưu tin nhắn nội bộ Admin, **không** đổi sang `waiting_customer`, **không** gửi email cho khách.
     - Nếu `is_internal == False`: cập nhật `last_admin_reply_at = now`, nếu Admin không chỉ định `new_status` thì tự chuyển `open | in_progress` → `waiting_customer` (hoặc áp dụng `new_status` nếu được chọn), và gửi email `support_ticket_reply` *(Architect Call: gửi tới chủ cửa hàng chưa bị xóa VÀ người tạo ticket là `staff` nếu email khác chủ tiệm, dedupe theo từng địa chỉ để không bỏ sót nhân viên trực tiếp mở ticket)*.
   - Admin cập nhật trạng thái/ưu tiên/phụ trách (`PATCH /api/v1/admin/support/tickets/{ticket_code}`): ghi nhận `resolved_at`/`closed_at`, ghi `AdminAuditLog("support.update")`.
4. **Dọn dẹp khi xóa tài khoản (`api/routers/auth.py:delete_account` — Architect Call):** Tự động chuyển mọi `SupportTicket` của cửa hàng sang `status = "closed"`, `closed_at = now`, giữ bản ghi để đối chiếu kiểm toán và ẩn tên người gửi trong `SupportTicketMessage` (`sender_label = "[Người dùng đã xóa]"` với `sender_role == "customer"`) để hàng đợi hỗ trợ mở của Admin không bị kẹt ticket của tài khoản đã đóng.

### 4.7 Quản lý Bảng giá 4 gói chuẩn (`SubscriptionPlan`) & Đồng bộ Quota/Giá từ DB
- Cho phép Admin xem & chỉnh sửa **4 gói chuẩn** (`trial`, `starter_monthly`, `starter_yearly`, `vip`) gồm: `name`, `description`, `price_vnd`, `ai_quota_monthly` (`0` = không giới hạn), `features_json`, `is_public`, `sort_order` (và `is_active` riêng cho gói `vip` nếu cần tạm ẩn cấp mới, không cho tắt `trial` / `starter_monthly` / `starter_yearly`).
- Khi Admin `PATCH /api/v1/admin/plans/{plan_code}` đổi `price_vnd` hoặc `ai_quota_monthly`, hệ thống **bắt buộc đặt `plan.is_custom_price = True`** để `seed_default_subscription_plans()` ([billing_service.py:213](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/api/services/billing_service.py#L213)) không ghi đè lại giá/quota sau khi server khởi động lại. Admin có thể gửi cờ `reset_to_env_default=True` để hoàn về mặc định trong `.env` (`is_custom_price = False`).
- **Đồng bộ đọc trực tiếp từ DB (`SubscriptionPlan`) thay cho giá trị hardcode:**
  - `api/routers/copilot.py` (`_compute_monthly_quota()` & thông báo vượt hạn mức ở `_prepare_copilot_turn()`): đọc `SubscriptionPlan.ai_quota_monthly` theo `sub.plan_code` (ưu tiên `sub.custom_ai_quota_monthly` nếu cửa hàng có hạn mức riêng; fallback về `Settings` chỉ khi thiếu dòng DB), dùng `{monthly_limit:,}` động thay vì hardcode `"1.000 lượt"`; giữ nguyên quy tắc `trial` tính theo kỳ 14 ngày còn `starter_monthly`/`starter_yearly`/`vip` reset đầu tháng.
  - `api/routers/admin.py` (`_resolve_effective_ai_quota()`): đọc `SubscriptionPlan.ai_quota_monthly` thay vì hardcode `copilot_monthly_quota_paid` / `copilot_monthly_quota_trial`.
  - `api/routers/store.py` (`GET /api/v1/subscription/vietqr`): đọc `price_vnd` từ `get_plan_by_code(db, settings, plan_code)` thay vì `settings.price_yearly_vnd` / `settings.price_monthly_vnd`.
  - `web/src/pages/AccountPage.tsx` & `web/src/pages/PricingPage.tsx`: hiển thị giá & hạn mức lượt hỏi AI (`features` / quota động từ `/api/v1/pricing` và `/api/v1/subscription`) thay cho chuỗi tĩnh `"1.000 lượt"` / `"100 lượt"`.
- Không mở `POST /api/v1/admin/plans` tạo mã gói mới ở Phase 03 — giữ nguyên `Literal` 4 gói chuẩn xuyên suốt Phase 02 (`schemas.py`, `CheckoutPage`, `PaywallModal`, `AdminStoresTab`, `AdminUsersTab`).

### 4.8 Thuật toán đánh giá Feature Flags (`api/services/feature_flags.py`)
Hàm chuẩn `is_feature_enabled(db: Session, flag_key: str, *, store_id: int | None = None, plan_code: str | None = None) -> bool`:
1. Đọc `FeatureFlag` theo `flag_key`. Nếu không tồn tại trong DB → mặc định trả `True` (fail-open cho cấu hình chưa seed, tránh khóa nhầm nghiệp vụ).
2. Nếu `not flag.is_enabled` hoặc `flag.rollout_mode == "off"` → trả `False`.
3. Nếu `store_id is not None` và `int(store_id) in (flag.blocked_store_ids_json or [])` → trả `False` (blacklist ưu tiên cao nhất).
4. Nếu `store_id is not None` và `int(store_id) in (flag.allowed_store_ids_json or [])` → trả `True` (whitelist cửa hàng).
5. Nếu `flag.rollout_mode == "all"` → trả `True`.
6. Nếu `flag.rollout_mode == "plans"` → trả `bool(plan_code and plan_code in (flag.allowed_plans_json or []))`.
7. Nếu `flag.rollout_mode == "stores"` → trả `False` (vì bước 4 không khớp whitelist).

**5 điểm thực thi backend (kèm xử lý trạng thái gói — Architect Call):**
- Khi `rollout_mode == "plans"`, `plan_code` truyền vào `is_feature_enabled()` phải dùng trạng thái hiệu lực: nếu `effective_subscription_status(sub) in {"trialing", "active"}` thì truyền `sub.plan_code`; ngược lại truyền `"expired"` (tránh cửa hàng trả phí đã hết hạn vẫn được hưởng flag của gói còn hạn).
- `support_tickets`: kiểm tra ở `POST /api/v1/support/tickets` → `HTTP 403` khi tắt.
- `self_serve_refunds`: kiểm tra ở `POST /api/v1/billing/refund-requests` → `HTTP 403` khi tắt.
- `kiotviet_po_push`: kiểm tra ở `POST /api/v1/orders/{order_id}/push-kiotviet` → `HTTP 403` khi tắt.
- `ai_cloud_copilot`: kiểm tra ở cả `run_copilot_agent_stream()` / `run_copilot_agent()` trong `api/services/copilot_agent.py` LẪN fallback `ask_grocery_copilot()` trong `api/services/copilot_service.py` → hạ êm xuống chế độ `"internal"`, không làm lỗi chat.
- `morning_digest`: kiểm tra trong `run_due_morning_digests()` (`morning_digest_service.py`) theo từng `store` VÀ tại `POST /api/v1/store/morning-digest/send-test` (`api/routers/store.py` → `HTTP 403` khi tắt).

---

## 5. Backend API Surface & Component Architecture

### 5.1 Chia module Backend (Companion Routers + Helpers)
1. **Shared helpers:**
   - `api/services/admin_audit.py`: trích `record_admin_audit(...)` dùng chung cho `admin.py`, `admin_ops.py`, `admin_platform.py`, `support.py` (tránh import chéo giữa các router).
   - `api/services/feature_flags.py`: `seed_default_feature_flags()`, `is_feature_enabled()`, `evaluate_flags_for_store()`.
2. **Sửa nhỏ tại `api/routers/admin.py`:**
   - Fix `get_admin_overview` (tách `vip_stores`, thêm `mrr_vnd`, `arr_vnd`, queue counts, trường KiotViet an toàn trên `AdminStoreRowOut`).
   - Fix `list_admin_users` / `_serialize_admin_user` (thêm `email_verified`, `locked_until`, `active_sessions_count`).
   - Bổ sung tham số query `q: str = Query(default="")` trên `GET /api/v1/admin/audit-logs`.
3. **Router mới `api/routers/admin_ops.py`** (`prefix="/admin"`, `dependencies=[Depends(require_admin_key)]`):
   - `GET /api/v1/admin/analytics/dashboard?months=6` → `AdminDashboardAnalyticsOut`
   - `GET /api/v1/admin/kiotviet/connections?status=all&q=` → `AdminKiotVietConnectionsResponse`
   - `POST /api/v1/admin/kiotviet/{store_id}/sync` → `AdminStoreSyncResponse`
   - `GET /api/v1/admin/ai-usage?days=30` → `AdminAiUsageResponse`
   - `POST /api/v1/admin/stores/{store_id}/diagnostics` → `AdminStoreDiagnosticsOut`
   - `POST /api/v1/admin/users/{user_id}/revoke-sessions` → `AdminRevokeSessionsResponse` (thu hồi mọi `UserSession` còn mở + tăng `user.token_version += 1`, ghi `AdminAuditLog("user.revoke_sessions")`)
   - `GET /api/v1/admin/logs/security?event_type=all&limit=100` → `AdminSecurityLogsResponse`
   - `GET /api/v1/admin/logs/emails?status=all&email_type=all&limit=100` → `AdminEmailLogsResponse` (chỉ metadata, kèm `can_retry`, **không** trả `body_text`/`body_html`)
   - `POST /api/v1/admin/logs/emails/{log_id}/retry` → `AdminEmailLogOut` (từ chối `400` nếu `status == "sent"` hoặc `body_text == REDACTED_SECRET_EMAIL_BODY`; gọi `_deliver_email_log_row` + ghi `AdminAuditLog("email.retry")`)
   - `GET /api/v1/admin/system/health?probe_edge=false` → `AdminSystemHealthOut` (ping DB thực `SELECT 1` + đo latency ms, trạng thái `PosSyncScheduler` heartbeat `last_tick_at`/`last_tick_error`, đếm `EmailLog` queued/retrying/failed 24h, tóm tắt `PosConnection` lỗi/cũ, optional probe Cloudflare Edge).
4. **Router mới `api/routers/admin_platform.py`** (gắn guard per-route để dùng chung prefix `/api/v1`):
   - Admin (`Depends(require_admin_key)`):
     - `GET /api/v1/admin/plans` → `list[AdminPlanOut]` (trả về đủ 4 gói chuẩn `trial`, `starter_monthly`, `starter_yearly`, `vip`)
     - `PATCH /api/v1/admin/plans/{plan_code}` → `AdminPlanOut` (chỉ áp dụng cho 4 mã gói chuẩn, hỗ trợ `reset_to_env_default`, audit `plan.update`)
     - `GET /api/v1/admin/announcements` → `list[SystemAnnouncementOut]`
     - `POST /api/v1/admin/announcements` → `201 SystemAnnouncementOut` (audit `announcement.create`)
     - `PATCH /api/v1/admin/announcements/{announcement_id}` → `SystemAnnouncementOut` (audit `announcement.update`)
     - `DELETE /api/v1/admin/announcements/{announcement_id}` → `AdminDeleteResponse` (audit `announcement.delete`)
     - `GET /api/v1/admin/feature-flags` → `list[FeatureFlagOut]`
     - `PATCH /api/v1/admin/feature-flags/{flag_key}` → `FeatureFlagOut` (audit `feature_flag.update`)
   - Customer/Public:
     - `GET /api/v1/system/announcements/active` (`Optional` auth via `get_optional_current_user` mới trong `api/auth.py` — **luôn** hạ mềm về `None` nếu cookie/token thiếu, hết hạn, bị thu hồi hoặc tài khoản khóa để không bao giờ trả `401`; lọc theo `is_active`, khung `starts_at`/`ends_at` và `audience`: khách vãng lai chỉ thấy `all`; user đã đăng nhập thấy `all | authenticated` + nhóm tương ứng `trial | paid | expired`)
     - `GET /api/v1/system/features` (`Depends(get_current_verified_user)` + `Depends(get_current_store)` → `{ "flags": dict[str, bool] }`)
5. **Router mới `api/routers/support.py`:**
   - Customer (`Depends(get_current_verified_user)` + `Depends(get_current_store)`, cho phép mọi trạng thái gói cước):
     - `GET /api/v1/support/tickets` → `list[SupportTicketSummaryOut]`
     - `POST /api/v1/support/tickets` → `201 SupportTicketDetailOut`
     - `GET /api/v1/support/tickets/{ticket_code}` → `SupportTicketDetailOut` (lọc `is_internal == False`)
     - `POST /api/v1/support/tickets/{ticket_code}/reply` → `SupportTicketDetailOut`
   - Admin (`Depends(require_admin_key)`):
     - `GET /api/v1/admin/support/tickets?status=all&category=all&priority=all&q=` → `AdminSupportTicketsResponse`
     - `GET /api/v1/admin/support/tickets/{ticket_code}` → `AdminSupportTicketDetailOut` (kèm tin nội bộ `is_internal`, tên shop, email chủ, gói cước hiện tại)
     - `POST /api/v1/admin/support/tickets/{ticket_code}/reply` → `AdminSupportTicketDetailOut` (audit `support.reply`, gửi email `support_ticket_reply` khi công khai)
     - `PATCH /api/v1/admin/support/tickets/{ticket_code}` → `AdminSupportTicketDetailOut` (audit `support.update`)
6. **Gắn vào `api/main.py`:** Mount `admin_ops_router`, `admin_platform_router`, `support_router` dưới `/api/v1`, và gọi `seed_default_feature_flags` trong `create_app()` cạnh `seed_default_subscription_plans`.
7. **Scheduler Heartbeat (`api/services/pos_scheduler.py`):** Thêm `status_snapshot()` đọc bản ghi `SystemHeartbeat("pos_scheduler")` trong DB (và cập nhật `SystemHeartbeat` sau mỗi vòng `_loop()`, bất kể chạy inline hay trong container `scheduler` riêng của `docker-compose.prod.yml`) để `GET /api/v1/admin/system/health` luôn có dữ liệu thật trong mọi mô hình triển khai.

---

## 6. Frontend Architecture (`/admin` Sidebar & Customer Integration)

### 6.1 Khung giao diện `/admin?section=...` ([AdminPage.tsx](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/web/src/pages/AdminPage.tsx))
Giữ nguyên màn hình đăng nhập Admin (email+password / `ADMIN_API_KEY`) tách biệt khỏi customer app, bỏ dải KPI 5 thẻ cố định + 4 tab ngang cũ, thay bằng bố cục **Sidebar trái 10 mục** (desktop cố định 248px bên trái, mobile gập vào ngăn kéo `Drawer`):

| # | Query `section` | Nhãn tiếng Việt | Badge | Component thực hiện |
| :-: | --- | --- | --- | --- |
| 1 | `overview` | Tổng quan | — | `AdminOverviewTab.tsx` *(Mới — 4 KPI gồm MRR + Trả phí tách VIP + Dùng thử + Khách hàng; Biểu đồ Recharts; Cột Cần xử lý bấm nhảy thẳng tới queue; Bảng khách gần đây)* |
| 2 | `users` | Khách hàng | Tổng user | `AdminUsersTab.tsx` *(Cập nhật — thêm badge xác minh email, trạng thái khóa tạm, số phiên đang mở, nút Thu hồi mọi phiên)* |
| 3 | `stores` | Cửa hàng | — | `AdminStoresTab.tsx` *(Cập nhật — sửa filter `"paid"` loại bỏ `vip` khớp số đếm mới; thêm badge trạng thái KiotViet + nút "Chẩn đoán" mở `AdminStoreDiagnosticsModal.tsx`)* |
| 4 | `plans` | Gói dịch vụ | — | `AdminPlansTab.tsx` *(Mới — quản lý 4 gói chuẩn: giá VND, quota AI/tháng, mô tả, features công khai, khôi phục mặc định `.env`)* |
| 5 | `payments` | Thanh toán | Chờ duyệt / đối soát | `AdminTransactionsTab.tsx` *(Giữ nguyên & kế thừa từ Phase 02 — gồm `AdminBillingQueuePanel` đối soát & hoàn tiền)* |
| 6 | `kiotviet` | Kết nối KiotViet | Số shop lỗi | `AdminKiotVietTab.tsx` *(Mới — lọc `all | healthy | failed | stale | never_synced | disconnected`, lỗi gần nhất, nút đồng bộ ngay cho từng shop)* |
| 7 | `ai` | AI Usage | — | `AdminAiUsageTab.tsx` *(Mới — KPI lượt hỏi/token thực/ước tính/chi phí VND-USD/độ trễ, biểu đồ ngày, top cửa hàng, lý do bị chặn)* |
| 8 | `support` | Hỗ trợ khách hàng | Ticket mở | `AdminSupportTab.tsx` *(Mới — hàng đợi lọc trạng thái/mức độ/loại, luồng hội thoại công khai + tab/toggle "Ghi chú nội bộ", gửi phản hồi, đổi trạng thái)* |
| 9 | `logs` | Nhật ký hệ thống | Email lỗi | `AdminLogsTab.tsx` *(Mới, thay thế `AdminOpsAndAuditTab.tsx` — 3 sub-tab: Thao tác quản trị có ô tìm kiếm, Nhật ký bảo mật, Nhật ký Email có nút Gửi lại an toàn)* |
| 10 | `config` | Cấu hình | — | `AdminConfigTab.tsx` *(Mới — chia 3 khối rõ ràng: Sức khỏe hệ thống DB/Scheduler/Cloudflare Edge/POS cron, Thông báo bảo trì & cập nhật CRUD, Feature Flags CRUD & rollout rules)* |

- Tương thích URL cũ: nếu vào `/admin` không có `?section=...`, mặc định hiển thị `overview`. Khi Admin bấm Đăng xuất (cả chế độ tài khoản lẫn `ADMIN_API_KEY`), xóa sạch các cache `admin-*` trong `QueryClient` để tránh sót dữ liệu trên RAM trình duyệt. *(Ghi chú: 2 file Vitest cũ `admin-commercial-console.test.tsx` và `commercial-features.test.tsx` gắn với bố cục 4 tab cũ — không sửa/chạy trong đợt implement hiện tại trừ khi bạn yêu cầu chạy test.)*

### 6.2 Tích hợp tối thiểu phía khách hàng
1. **`web/src/components/SystemAnnouncementBanner.tsx` trong `AppShell.tsx` & `PublicLayout.tsx`:**
   - Gọi `GET /api/v1/system/announcements/active` với queryKey phụ thuộc `(user?.id ?? "anon", subscription?.plan_code ?? "none", subscription?.status ?? "none")` để banner cập nhật ngay lập tức khi đăng nhập hoặc vừa nâng cấp gói; gắn vào cả `AppShell.tsx` lẫn `PublicLayout.tsx` (`LandingPage`, `PricingPage` nhận đúng thông báo `audience="all"`). Hiển thị thanh thông báo gọn với màu theo `severity`, CTA an toàn và nút đóng lưu ID đã ẩn trong `localStorage` nếu `is_dismissible === true`.
2. **`web/src/components/settings/AccountSupportSection.tsx` trong `AccountPage.tsx` (`/app/settings?section=support`) & `AppShell.tsx`:**
   - Thêm `"support"` vào `AccountSection` & `parseSectionParam()` tại [AccountPage.tsx](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/web/src/pages/AccountPage.tsx#L85-L146), nhóm `"DỮ LIỆU & HỖ TRỢ"` trên sidebar Settings, và thêm vào menu tài khoản `AppShell.tsx` (`raw === "support"`).
   - Fetch `GET /api/v1/system/features` với queryKey theo `(user?.id, store?.id, subscription?.plan_code, subscription?.status)` và invalidate khi gói cước thay đổi. Hiển thị form gửi ticket + lịch sử trao đổi 2 chiều (chỉ tin công khai), tuân thủ flag `support_tickets`.

---

## 7. Left to the Builder (Authoritative Implementation Defaults)
Các điểm chi tiết sau để đội implement quyết định gọn theo chuẩn giao diện hiện tại của dự án mà không làm thay đổi kiến trúc:
- Cách chia nhỏ file sub-component trong `web/src/components/admin/` nếu một tab mới vượt ~500 dòng.
- Lựa chọn biểu đồ `ResponsiveContainer` + `BarChart`/`AreaChart` của `recharts` (`2.15.3`, đã có trong `web/package.json`) với bảng màu emerald/slate hiện hữu (`#0F7B4F`, `#526058`, `#E3E7E4`).
- Chi tiết pagination / load-more mặc định (`limit=50..100`) và responsive breakpoint trên table Admin.
- Chi tiết format số/ngày (`Intl.NumberFormat("vi-VN")` và `Asia/Ho_Chi_Minh`) tái sử dụng helper trong `web/src/components/admin/types.ts` và `web/src/lib/api.ts`.
