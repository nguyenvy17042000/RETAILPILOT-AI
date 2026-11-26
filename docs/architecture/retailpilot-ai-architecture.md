# Kiến trúc Hệ thống RETAILPILOT AI (Full-Stack SaaS KiotViet-First)

> Tài liệu kiến trúc cập nhật ngày **25/11/2026**, đồng bộ trực tiếp với mã nguồn production đang chạy tại `https://retailpilot.tutorhub.id.vn` (`78 HTTP ops / 68 paths`, `16 bảng ORM`, `19 service modules`, `React 19 SPA Simplified IA`, `Agentic Copilot v3`, KiotViet-only và `P0 Production Security Hardening`).

---

## 1. Sơ đồ Kiến trúc Tổng thể SaaS

*(Các bản vẽ vector gốc cho lõi tính toán 3 tệp vẫn được lưu làm tài liệu đối chiếu tại [retailpilot-ai-architecture.svg](retailpilot-ai-architecture.svg) và [retailpilot-ai-architecture.png](retailpilot-ai-architecture.png)).*

```mermaid
flowchart TB
    subgraph CLIENT["Tầng 1 · Frontend SPA Simplified IA (React 19 + TypeScript + Tailwind v4 + SW v2)"]
        PUB["Công khai: /, /pricing, /login, /register (+ LegalModal)"]
        ONB["Onboarding 3 bước: /app/connect (Discover -> Chi nhánh -> Sync 12T + SyncProgressBar)"]
        APP["Không gian Chủ tiệm: /app (Tổng quan + Dự báo), /app/orders (Lập đơn + Lịch sử PO), /app/products (Tồn kho + Dự báo + Drawer), /app/assistant (Copilot v3 SSE), /app/settings"]
        ADM["Admin Commercial Console (/admin): 4 Tab — Cửa hàng, Tài khoản, Giao dịch & Doanh thu, Vận hành & Audit Log"]
    end

    subgraph EDGE["Tầng 2 · Truy cập HTTPS & Bảo vệ Biên"]
        TUN["Cloudflare Tunnel (https://retailpilot.tutorhub.id.vn) / Caddy Auto-HTTPS (VPS Docker)"]
        MW["FastAPI Security Middleware: HSTS, X-Frame-Options DENY, nosniff, No-Cache SPA/SW, Ẩn /docs trên Production, Auth Rate-Limiter (429)"]
    end

    subgraph API["Tầng 3 · Backend SaaS Multi-Tenant (FastAPI · api/)"]
        AUTH["Auth & RBAC: JWT HS256 (Secure HttpOnly Cookie + Bearer) · bcrypt · owner/admin/staff · Paywall 402"]
        RTR["9 Routers (78 HTTP ops / 68 paths): auth, store, datasets, dashboard, orders, copilot, pos-sync, webhooks, admin"]
        COP["Copilot Agentic v3: SSE Streaming, Tool Calling, Horizon Scaling, Action Proposals (2-step confirm), Store Memories, Masking & Guardrails"]
        POS["KiotViet 2-Way Engine: Encrypt-then-MAC, Discover, 1-Branch Filter, 365d/14d Merge, Nightly Scheduler (UTC+7), Draft PO Push & Reconcile"]
        BILL["Billing & Notify: VietQR EMVCo Offline SVG (NAPAS 247 CRC-16) · Fail-Closed Webhook (503) · Resend REST / SMTP Email"]
    end

    subgraph CORE["Tầng 4 · Lõi AI & Tối ưu Toán học Thuần Python (src/ — Deterministic)"]
        CLN["cleaner.py & planning_inputs.py: Cắt PII (Luật 91/2025), 3 cờ kiểm toán, đối chiếu tồn/báo giá"]
        ML["analytics.py & forecasting.py: ABC, monthly_summary, Walk-forward 5 mô hình (0% leakage), Auto-Fallback"]
        OPT["simulator.py & optimizer.py: Google OR-Tools MIP (2 pha), FIFO, Pack/MOQ, trừ hàng đang về, chặn biên lãi âm"]
    end

    subgraph DATA["Tầng 5 · Lưu trữ & Dịch vụ Ngoài"]
        DB["SQLAlchemy 2.0 (16 bảng ORM, cô lập store_id): SQLite WAL (local) / PostgreSQL 16 (VPS prod)"]
        CF["Cloudflare Edge Worker (retailpilot-edge): R2 (uploads), Workers AI (llama-3.3-70b), AI Gateway, KV"]
        KVAPI["KiotViet Public API (Đọc: /branches, /suppliers, /products, /invoices, /purchaseorders · Ghi: POST /purchaseorders isDraft=true)"]
        RES["Resend REST API (no-reply@tutorhub.id.vn)"]
    end

    CLIENT --> TUN --> MW --> AUTH --> RTR
    RTR --> COP & POS & BILL
    POS --> CLN --> ML --> OPT
    COP --> OPT
    COP --> DB & CF
    POS --> DB & CF
    POS <--> KVAPI
    BILL --> DB & RES
```

---

## 2. Luồng Nghiệp vụ Khép kín 2 Chiều với KiotViet (Sequence)

```mermaid
sequenceDiagram
    actor U as Chủ cửa hàng (Owner)
    participant UI as React SPA (/app/*)
    participant API as FastAPI Backend
    participant KV as KiotViet Public API
    participant ML as Core Engine (src/ + OR-Tools)
    participant DB as SQLite WAL / PostgreSQL

    U->>UI: Kết nối KiotViet (Tên gian hàng, Client ID, Secret)
    UI->>API: POST /api/v1/pos-sync/discover
    API->>KV: Lấy chi nhánh, danh sách NCC & tổng SKU
    KV-->>API: Danh sách chi nhánh + NCC thật
    U->>UI: Chọn 1 chi nhánh & bấm Đồng bộ
    UI->>API: POST /api/v1/pos-sync/run (polling /progress)
    API->>KV: Kéo hóa đơn (12T đầu / 14N định kỳ), tồn kho, phiếu đang về
    API->>ML: Làm sạch + Walk-forward ML + monthly_summary
    ML-->>DB: Lưu DatasetUpload + AnalysisSnapshot + SyncDiagnostics

    U->>UI: Mở Nhập hàng (/app/orders), chọn ngân sách & khung 7/14/30N
    UI->>API: POST /api/v1/orders/optimize
    API->>ML: solve_ortools_mip() (FIFO, Pack/MOQ, trừ hàng đang về, chặn lỗ)
    ML-->>UI: Phương án tối ưu tách theo từng NCC KiotViet

    U->>UI: Chốt đơn (PO-xxxxx) & bấm Tạo phiếu tạm KiotViet
    UI->>API: POST /api/v1/orders/{id}/push-kiotviet
    API->>KV: POST /purchaseorders (isDraft=true)
    KV-->>DB: Trả mã PNxxxxxx -> cập nhật Đang về (+X) & chặn đẩy trùng (409)

    Note over API,KV: Đồng bộ nhanh hoặc lịch tự động hằng đêm (UTC+7)
    API->>KV: Đối soát trạng thái PNxxxxxx (Hoàn thành / Đã hủy)
    KV-->>DB: Cập nhật tồn thực tế & trạng thái đơn trên RetailPilot AI
```

---

## 3. Ranh giới Bảo mật & Quyền riêng tư (Trust Boundaries)

1. **Cô lập đa khách hàng (Tenant Isolation):** Mọi truy vấn dữ liệu kinh doanh, đơn nhập, phiên chat, bộ nhớ quy tắc và tool của Trợ lý AI đều ép điều kiện `store_id` từ JWT đã xác thực ở tầng server — không nhận `store_id` tùy ý từ client.
2. **Tách biệt khóa mật mã & Fail-Fast Production:**
   - `JWT_SECRET` (ký phiên đăng nhập) và `CREDENTIAL_ENCRYPTION_KEY` (mã hóa khóa API KiotViet theo Encrypt-then-MAC PBKDF2-SHA256 + HMAC-SHA256) bắt buộc tách riêng tối thiểu 32 ký tự khi `APP_ENV=production`.
   - `EXPOSE_DEV_RESET_CODE=false`, `COOKIE_SECURE=true` trên HTTPS, ẩn `/docs` / `/redoc` / `/openapi.json` (`404`), gắn đủ security headers (HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`).
   - Auth endpoints có `SlidingWindowRateLimiter` (`429` + `Retry-After`) chống brute-force mật khẩu và OTP 6 số.
   - Webhook thanh toán `POST /api/v1/webhooks/vietqr` **fail-closed (`503`)** khi `PAYMENT_WEBHOOK_SECRET` chưa được thiết lập.
3. **Bảo vệ dữ liệu kinh doanh trước Cloud AI (`copilot_masking.py`, `copilot_security.py`):**
   - Bỏ PII khách mua lẻ ngay từ tầng đồng bộ.
   - Hỗ trợ **Ẩn giá vốn (`ai_mask_cost`)** và **Chế độ cơ bản nội bộ (`ai_cloud_enabled=false`)**.
   - Chặn prompt injection, che bí mật đầu ra, giới hạn lượt theo tháng (`100` trial / `1.000` trả phí) và bắt buộc **xác nhận 2 bước** (`copilot_action_proposals`) trước mọi hành động thay đổi dữ liệu.

---

## 4. Bản đồ Module & Hợp đồng Dữ liệu

| Tầng | Module / Thư mục | Vai trò & Hợp đồng chính | Cơ chế an toàn cốt lõi |
| :--- | :--- | :--- | :--- |
| **1. Core AI (`src/`)** | `cleaner.py`, `planning_inputs.py`, `analytics.py`, `forecasting.py`, `optimizer.py`, `simulator.py` | Làm sạch, dự báo Walk-forward 5 mô hình, tối ưu vốn OR-Tools MIP (2 pha) | 0% data leakage, cắt PII, chặn biên lãi âm, hậu kiểm 100% ngân sách |
| **2. Sync KiotViet** | `pos_sync_service.py`, `pos_scheduler.py`, `pos_sync_progress.py`, `kiotviet_po_service.py` | Discover, đồng bộ 1 chi nhánh (365d/14d), lịch đêm UTC+7, đẩy/đối soát `PNxxxxxx`, xuất Excel 6 cột/ZIP | Encrypt-then-MAC, lọc hóa đơn hủy, chống đẩy trùng `409`, không retry mù `POST` |
| **3. Copilot v3** | `copilot_agent.py`, `copilot_tools.py`, `copilot_actions.py`, `copilot_rich.py`, `copilot_masking.py`, `copilot_security.py`, `copilot_knowledge.py`, `copilot_service.py` | Streaming SSE, tool-calling đa bước, ngoại suy khung ngày minh bạch, thẻ biểu đồ/bảng, Store Memories, xác nhận 2 bước | 5 lớp guardrail, ẩn giá vốn, tách lịch sử theo `user_id` & `store_id`, `CopilotAuditLog` |
| **4. Auth & Billing** | `auth.py`, `routers/auth.py`, `routers/store.py`, `routers/webhooks.py`, `routers/admin.py`, `vietqr_service.py`, `email_service.py`, `rate_limit.py` | JWT Cookie/Bearer, RBAC, VietQR EMVCo offline SVG, Resend/SMTP Email, Admin Console 4 tab | Fail-fast prod check, rate-limit `429`, webhook fail-closed `503`, `AdminAuditLog` |
| **5. Frontend (`web/`)** | 10 trang định tuyến + 31 component + `public/sw.js` (`v2`) | Simplified IA (`/app`, `/app/orders`, `/app/products`, `/app/assistant`, `/app/settings`, `/admin`) | `Cache-Control: no-store` cho HTML/SW, legacy route redirects, inline validation |
| **6. Triển khai** | `Dockerfile`, `docker-compose.prod.yml`, `deploy/Caddyfile`, `deploy/backup_postgres.sh`, `cloudflare/worker.js`, `scripts/rotate_security_keys.py` | Đóng gói production (PostgreSQL 16 + Caddy SSL + Cloudflare Edge + xoay khóa an toàn) | Backup DB tự động trước xoay khóa & định kỳ hằng ngày |
