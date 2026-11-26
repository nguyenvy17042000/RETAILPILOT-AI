# BÁO CÁO HIỆN TRẠNG DỰ ÁN RETAILPILOT AI

**Nền tảng SaaS KiotViet-First hỗ trợ ra quyết định nhập hàng, quản lý tồn kho và tối ưu vốn lưu động ứng dụng Trí tuệ Nhân tạo cho tiệm tạp hóa & cửa hàng bán lẻ độc lập (1 chi nhánh)**

- **Ngày cập nhật báo cáo:** 25/11/2026 (đồng bộ sau các đợt nâng cấp: **Kiến trúc thông tin tinh gọn (Simplified IA)**, **Trợ lý AI Agentic v3 (Streaming & Action Proposals)**, **Thương mại hóa VietQR + Admin Console 4 tab**, **UX vòng đời đơn nhập khép kín**, **Email Resend thật**, **Hardening Bảo mật Production P0**, **Khắc phục Audit KiotViet Gói 1 + Gói 2** và **Bộ 5 Tính năng Giá trị Khách hàng Thực tế**)
- **Kiến trúc hiện tại:** Full-stack SaaS — Core AI/Optimization Engine (Python) + FastAPI REST API (**78 HTTP operations / 68 paths · 16 bảng ORM · 19 service modules**) + React 19 SPA (**10 trang định tuyến chính · 31 component UI**) + KiotViet Public API 2 chiều (chỉ kết nối KiotViet thật, đã gỡ chế độ dữ liệu mẫu/mock) + Cloudflare Edge Services (Workers, R2, Workers AI, AI Gateway, KV, Tunnel) + Resend Email & VietQR EMVCo offline
- **Địa chỉ triển khai live:** `https://retailpilot.tutorhub.id.vn` (`APP_ENV=production`, `COOKIE_SECURE=true`, `POS_SYNC_SCHEDULER_ENABLED=true`)
- **Phạm vi sản phẩm:** Chuyên sâu cho cửa hàng bán lẻ độc lập 1 chi nhánh dùng **KiotViet** — phân quyền rõ ràng **Quản trị hệ thống (`admin`)**, **Chủ cửa hàng (`owner`)** và lớp bảo vệ RBAC cho tài khoản **Nhân viên (`staff`)** ở tầng API & UI.

---

## 1. Tổng quan Nghiệp vụ & Định vị Sản phẩm

### 1.1. Định vị cốt lõi (KiotViet-First, không trùng lặp ERP/POS)
> **KiotViet giúp chủ tiệm quản lý việc kinh doanh hằng ngày. RetailPilot AI giúp chủ tiệm quyết định nên nhập hàng gì, nhập bao nhiêu và phân bổ số vốn đang có sao cho sinh lời cao nhất.**

Chủ tiệm tạp hóa, siêu thị mini, cửa hàng mẹ & bé 1 chi nhánh đang dùng KiotViet thường xoay vòng vốn mỗi 7–30 ngày và gặp 4 bài toán sát sườn:
1. **Thao tác thủ công rời rạc & dữ liệu lẫn nhiễu:** Xuất Excel tay dễ nản; dữ liệu thực tế thường lẫn hóa đơn hủy, mã hàng thiếu giá vốn hoặc nhiều chi nhánh dễ cộng nhầm tồn kho.
2. **Đứt hàng món bán chạy & ôm vốn hàng bán chậm:** Thiếu cảnh báo số ngày đủ bán kèm hàng chờ về khiến hàng chủ lực đứt kệ trong khi hàng chậm tồn > 45 ngày chôn vốn.
3. **Giới hạn vốn tiền mặt (Capital Allocation):** Tiền nhập mỗi đợt thấp hơn tổng nhu cầu lý tưởng; chia vốn cảm tính dễ bỏ sót quy cách đóng kiện (`pack_size`), `MOQ`, hàng đang về hoặc nhập nhầm mã bán dưới giá vốn.
4. **Khoảng cách giữa kế hoạch nhập và thao tác đặt hàng thực tế:** Chủ tiệm cần đồng thời tin nhắn **Zalo** gửi từng NCC, file **Excel 6 cột chuẩn import KiotViet**, và khả năng **đẩy thẳng Phiếu tạm `PNxxxxxx` lên KiotViet** rồi tự đối soát khi nhận kho.

### 1.2. Vòng đời khép kín 2 chiều với KiotViet
> **Kết nối KiotViet 3 bước (chọn 1 chi nhánh) → Đồng bộ lịch sử 12 tháng + tự đồng bộ tăng dần 14 ngày hằng đêm (UTC+7) → Chẩn đoán chất lượng dữ liệu → Dự báo nhu cầu nhân quả Walk-forward ML → Tối ưu chia vốn Google OR-Tools MIP → Chốt đơn `PO-xxxxx` → Đẩy Phiếu tạm `PNxxxxxx` lên KiotViet / Xuất Excel-ZIP chuẩn KiotViet / Copy Zalo / PDF → Tự đối soát `Hoàn thành`/`Đã hủy` & cập nhật tồn kho → Trợ lý AI Agentic v3 phân tích, mô phỏng vốn và hỗ trợ thao tác có xác nhận 2 bước.**

### 1.3. Kiến trúc Thông tin Tinh gọn (Simplified IA — chống Feature Bloat)
Từ ngày 25/11/2026, giao diện Chủ cửa hàng được rút gọn từ 5 màn hình rời rạc xuống **3 không gian nghiệp vụ chính + 1 không gian Trợ lý AI riêng + Menu Cài đặt cửa hàng**:

| Mục điều hướng | Route chính | Nghiệp vụ sở hữu trọn vẹn | Redirect tương thích ngược |
| --- | --- | --- | --- |
| **01. Tổng quan** | `/app` | Tình hình cửa hàng, đề xuất nhập hàng ưu tiên, biểu đồ so sánh doanh thu dự báo (`TB toàn kỳ · TB 3 tháng · Dự báo`), hộp thoại giải thích phương pháp dự báo, danh sách *Việc cần xử lý*. | `/app/forecast` → `/app` |
| **02. Nhập hàng** | `/app/orders` | Toàn bộ vòng đời Purchase Order: tab **`Lập đơn mới`** (chọn vốn, hiển thị đúng số tiền & tỷ lệ `Ngân sách còn lại`, chỉnh số lượng, phân biệt rõ `Mặc định hệ thống` `pack=1/MOQ=1/giao 2 ngày` với `Đã tùy chỉnh` và ghi chú hàng đang về dự kiến `~2 ngày`, xuất bản nháp Excel/PDF, banner nhắc đơn đã chốt chưa đẩy KiotViet, chốt đơn dẫn tới đẩy phiếu KiotViet ngay) + tab **`Lịch sử đơn nhập`** (giữ `?orderId=`, đẩy/đối chiếu KiotViet, `Xóa đơn` an toàn cho đơn chưa đẩy). | — |
| **03. Hàng hóa** | `/app/products` | Gộp Tồn kho + Dự báo nhu cầu theo từng sản phẩm + Hàng chờ nhập (`Đang về: +X`) + **`ProductDetailDrawer`** phân tích khả năng đáp ứng nhu cầu, hỏi AI về mã hàng hoặc đưa thẳng sang Nhập hàng. | `/app/inventory` → `/app/products` |
| **04. Trợ lý AI** | `/app/assistant` | Không gian hội thoại toàn màn hình (Agentic Copilot v3): streaming SSE, `@` nhắc sản phẩm/NCC, thẻ biểu đồ/bảng/mô phỏng vốn, nút bàn giao sang bản nháp Nhập hàng, thẻ xác nhận hành động 2 bước và quản lý Quy tắc cửa hàng. | `/app/copilot` → `/app/assistant` |
| **05. Cài đặt** *(Menu cửa hàng)* | `/app/settings` | 4 nhóm cấu hình: *Thông tin cửa hàng*, *Kết nối KiotViet & Chất lượng dữ liệu*, *Gói cước & Thanh toán VietQR*, *Quy tắc & Bảo mật AI*. | `/app/account` → `/app/settings`<br/>`/app/account/data` → `/app/settings?section=kiotviet` |

### 1.4. Phân quyền & Mô hình Thương mại hóa (SaaS)

| Vai trò | Phạm vi & Quyền hạn | Điểm truy cập |
| --- | --- | --- |
| **`admin`** (Quản trị nền tảng) | Bảng điều khiển thương mại 4 tab: quản lý cửa hàng & duyệt/từ chối/gia hạn/thu hồi gói cước, cấp VIP trọn đời, tùy chỉnh hạn mức AI, CRUD tài khoản khách hàng, sổ giao dịch & doanh thu VietQR, chạy đồng bộ POS thủ công, kiểm tra Cloudflare Edge và xem nhật ký kiểm toán quản trị (`admin_audit_logs`). | `/admin` |
| **`owner`** (Chủ cửa hàng) | Toàn quyền trên 1 chi nhánh KiotViet cô lập theo `store_id`: kết nối KiotViet, đồng bộ nhanh/12 tháng, xem giá vốn & lãi gộp, lập/chốt/xóa đơn nhập chưa đẩy, đẩy Phiếu tạm `PNxxxxxx`, thiết lập Quy tắc cửa hàng cho AI và nâng cấp gói qua VietQR. | `/app/connect`, `/app`, `/app/orders`, `/app/products`, `/app/assistant`, `/app/settings` |
| **`staff`** *(RBAC tầng API & UI)* | Chặn cấu hình KiotViet, chặn đẩy/xóa đơn nhập, chặn giá vốn/lãi gộp trên AI (`403`); được tra cứu tồn kho, số ngày đủ bán và xuất phiếu hỗ trợ vận hành theo quyền. | `/app/*` (chế độ giới hạn) |

**Gói cước thương mại & Thanh toán VietQR:**
- **Dùng thử 14 ngày (`trial`):** Miễn phí, không cần thẻ, đầy đủ tính năng KiotViet + `100` lượt Trợ lý AI.
- **Gói Tháng (`starter_monthly`):** `199.000đ / tháng`, đồng bộ KiotViet mỗi đêm + `1.000` lượt Trợ lý AI/tháng.
- **Gói Năm (`starter_yearly`):** `1.990.000đ / năm` (tiết kiệm ~17%), `1.000` lượt Trợ lý AI/tháng + hỗ trợ thiết lập ban đầu.
- **Gói VIP / Tùy chỉnh (`vip`):** Hỗ trợ cấp trọn đời (`is_lifetime`) và hạn mức AI tùy biến (`custom_ai_quota_monthly`) từ `/admin`.
- **VietQR EMVCo offline (`vietqr_service.py`):** Tự sinh mã QR chuẩn NAPAS 247 (SVG data URI, không phụ thuộc API ngoài) điền sẵn đúng số tiền và nội dung `RETAILPILOT <email>` vào tài khoản ngân hàng thật cấu hình qua `.env` (đã xác minh khớp 100% CRC chuẩn Vietcombank `BIN 970436`). Khách quét chuyển khoản → gửi xác nhận → Admin duyệt 1 chạm trên `/admin` (tự ghi sổ doanh thu & biên nhận cho khách; sẵn sàng bật webhook tự động SePay/PayOS khi điền `PAYMENT_WEBHOOK_SECRET`).

---

## 2. Kiến trúc Tổng thể & Cấu trúc Dự án

### 2.1. Sơ đồ kiến trúc hệ thống (25/11/2026)

```mermaid
flowchart TB
    subgraph CLIENT["Tầng Giao diện Simplified IA (React 19 + TypeScript + Tailwind v4 + SW v2)"]
        PUB["Công khai: /, /pricing, /login, /register (+ LegalModal)"]
        ONB["Onboarding 3 bước: /app/connect (Discover -> Chi nhánh -> Đồng bộ 12T + SyncProgressBar)"]
        APP["Không gian Chủ tiệm (/app/*): Tổng quan, Nhập hàng (Lập đơn + Lịch sử PO), Hàng hóa (+ ProductDetailDrawer), Trợ lý AI (SSE v3), Cài đặt"]
        ADM["Admin Commercial Console (/admin): 4 Tab — Cửa hàng, Tài khoản, Giao dịch & Doanh thu, Vận hành & Audit Log"]
    end

    subgraph EDGE_IN["Cổng truy cập HTTPS & Bảo mật Biên"]
        TUN["Cloudflare Tunnel -> https://retailpilot.tutorhub.id.vn"]
        CAD["Docker Production: Caddy Auto-HTTPS (deploy/Caddyfile)"]
    end

    subgraph BACKEND["Backend SaaS Hardened (FastAPI · retailpilot_ai/api/)"]
        SEC["Bảo mật P0: Fail-Fast Prod Check · Security Headers · Rate Limit Auth (429) · No-Cache SPA/SW · Ẩn /docs"]
        AUTH["Auth & Tenant Guard: JWT HS256 (Cookie Secure HttpOnly + Bearer) · bcrypt · RBAC · Paywall 402"]
        ROUTERS["9 API Routers (78 HTTP ops / 68 paths): auth, store, datasets, dashboard, orders, copilot, pos-sync, webhooks, admin"]
        SCHED["Dedicated Nightly POS Scheduler (UTC+7 + PG Advisory Lock) + Auto PO Reconciliation"]
        SERVICES["19 Service Modules: Copilot Agentic v3 (8 files), KiotViet Sync/PO (4 files), Engine Adapter, VietQR, Resend/SMTP Email, Rate Limit, Storage, PDF"]
    end

    subgraph CORE["Lõi AI & Toán học thuần Python (retailpilot_ai/src/)"]
        CLN["cleaner.py & planning_inputs.py: Làm sạch, Cắt PII, Đối chiếu 3 nguồn"]
        ANA["analytics.py & forecasting.py: Phân tầng ABC, Walk-forward ML nhân quả (0% leakage)"]
        OPT["simulator.py & optimizer.py: Google OR-Tools MIP, FIFO, Pack/MOQ, Chặn lãi âm"]
    end

    subgraph DATA["Lưu trữ Dữ liệu"]
        DB["SQLAlchemy 2.0 (16 bảng ORM + additive migrations): SQLite WAL (local) / PostgreSQL 16 (VPS prod)"]
        FS["Local Storage (/storage + backups/)"]
    end

    subgraph CF["Cloudflare Edge Services (retailpilot-edge Worker)"]
        R2["Cloudflare R2 (retailpilot-uploads)"]
        WAI["Cloudflare Workers AI (llama-3.3-70b) + AI Gateway"]
        KV["Cloudflare KV (retailpilot-cache)"]
    end

    subgraph EXT["Tích hợp Bên ngoài"]
        KVAPI["KiotViet Public API 2 chiều (Đọc danh mục/hóa đơn/tồn/NCC · Ghi Phiếu tạm isDraft=true)"]
        MAIL["Resend REST API (no-reply@tutorhub.id.vn) / SMTP"]
        PAY["VietQR EMVCo Offline (+ Webhook SePay/PayOS fail-closed)"]
    end

    CLIENT --> TUN & CAD
    TUN & CAD --> SEC --> AUTH --> ROUTERS --> SERVICES
    SCHED --> SERVICES
    SERVICES --> CLN --> ANA --> OPT
    SERVICES --> DB & FS
    SERVICES --> R2 & WAI & KV
    SERVICES <--> KVAPI
    SERVICES --> MAIL & PAY
```

### 2.2. Cấu trúc thư mục dự án

```text
retailpilot_ai/
├── src/                          # Lõi AI, làm sạch dữ liệu, dự báo ML & tối ưu OR-Tools MIP
│   ├── config.py                 # Chuẩn cột, alias tiếng Việt, ngưỡng phân tích
│   ├── cleaner.py                # Làm sạch dữ liệu bán hàng, 3 cờ kiểm toán, cắt PII, SHA-256
│   ├── planning_inputs.py        # Đọc & đối chiếu tồn kho + điều kiện nhập hàng
│   ├── analytics.py              # Phân tích tổng quan, monthly_summary, phân tầng ABC, bất thường
│   ├── forecasting.py            # Dự báo nhân quả walk-forward (5 mô hình + Auto-Fallback)
│   ├── simulator.py              # PurchaseContext & mô phỏng kịch bản vốn/giá
│   ├── optimizer.py              # Bộ giải quy hoạch nguyên Google OR-Tools MIP + Safe Greedy
│   └── copilot.py                # Lớp tiện ích phân tích câu hỏi tiếng Việt lõi
│
├── api/                          # Backend SaaS FastAPI đa khách hàng (Multi-tenant)
│   ├── main.py                   # FastAPI factory, fail-fast prod checks, security headers, no-cache SPA/SW, ẩn /docs
│   ├── config.py                 # Settings .env + production_security_errors() / warnings()
│   ├── db.py                     # SQLAlchemy 2.0, TZDateTime, SQLite WAL + busy_timeout, _ensure_columns
│   ├── models.py                 # 16 bảng ORM cô lập chặt theo store_id
│   ├── schemas.py                # Pydantic v2 DTOs (Auth, Orders, Copilot v3, VietQR, Admin)
│   ├── auth.py                   # JWT HS256, bcrypt, RBAC (admin/owner/staff), Paywall 402
│   ├── routers/                  # 9 routers — 78 HTTP operations / 68 paths
│   │   ├── auth.py               # Đăng ký/đăng nhập/đăng xuất, /me, quên/đặt lại MK + rate-limit
│   │   ├── store.py              # Cửa hàng, SKU overrides, gói cước, VietQR SVG, lịch sử thanh toán
│   │   ├── datasets.py           # Lịch sử đồng bộ & lưu monthly_summary trong AnalysisSnapshot
│   │   ├── dashboard.py          # Tổng quan (/summary), Hàng hóa (/inventory), Dự báo (/forecast)
│   │   ├── orders.py             # Tối ưu MIP, xuất nháp preview Excel/PDF, chốt/xóa PO, đẩy & đối chiếu KiotViet, Zalo, PDF
│   │   ├── copilot.py            # Agentic Copilot v3: /ask, /ask/stream (SSE), sessions, memories, mentions, actions, feedback
│   │   ├── pos_sync.py           # Discover, Config, Test, Run (14 ngày / 12 tháng), Progress polling (chỉ KiotViet thật, chặn mock)
│   │   ├── webhooks.py           # Webhook VietQR SePay/PayOS (fail-closed 503 khi chưa đặt secret)
│   │   └── admin.py              # Commercial Console: overview, stores, users CRUD, subscriptions, transactions, audit-logs
│   └── services/                 # 19 module nghiệp vụ chuyên biệt
│       ├── engine_adapter.py     # Cầu nối lõi src/, chuẩn hóa JSON-safe & ngoại suy SKU mới
│       ├── pos_adapters.py       # Chuẩn hóa định dạng bảng đầu vào nội bộ
│       ├── pos_sync_service.py   # KiotViet API client: Encrypt-then-MAC, discover, 1 chi nhánh, 365d/14d merge, cảnh báo tràn trang/PO & tỷ trọng doanh thu
│       ├── pos_scheduler.py      # Điều phối đồng bộ, đối soát PNxxxxxx, khóa PostgreSQL advisory lock, cron đêm UTC+7 & entrypoint độc lập
│       ├── pos_sync_progress.py  # Theo dõi tiến trình đồng bộ theo từng giai đoạn cho UI polling
│       ├── kiotviet_po_service.py # Excel 6 cột & ZIP chuẩn KiotViet, đẩy Phiếu tạm isDraft=true
│       ├── copilot_agent.py      # Bộ điều phối Agentic v3 (streaming SSE, tracking conversation_horizon_days, multi-step tools)
│       ├── copilot_service.py    # Chế độ cơ bản nội bộ + tương thích điều phối hỏi đáp
│       ├── copilot_tools.py      # Hệ thống tool đọc dữ liệu & mô phỏng (scaling 7/14/30d + ngoại suy minh bạch >30d)
│       ├── copilot_actions.py    # Tạo & thực thi Action Proposals 2 bước có xác nhận (chốt đơn, cập nhật SKU, sync, draft handoff)
│       ├── copilot_rich.py       # Tạo thẻ rich UI (biểu đồ 3 cột doanh thu, bảng sản phẩm, thẻ phương án vốn, CTA /app)
│       ├── copilot_masking.py    # Ẩn giá vốn/PII trước khi gửi Cloud LLM
│       ├── copilot_security.py   # Guardrail chống prompt injection, rate-limit, kiểm toán & che bí mật
│       ├── copilot_knowledge.py  # Tri thức sản phẩm & chỉ dẫn tuyến đường theo Simplified IA mới
│       ├── vietqr_service.py     # Sinh chuỗi EMVCo/NAPAS 247 CRC-16 & ảnh QR SVG offline
│       ├── email_service.py      # Gửi email thật qua Resend REST API / SMTP (465 SSL & STARTTLS) / Console
│       ├── rate_limit.py         # SlidingWindowRateLimiter an toàn đa luồng cho Auth endpoints
│       ├── storage_service.py    # Adapter Local / Cloudflare R2 Edge Worker / S3 SigV4
│       └── pdf_export.py         # Xuất phiếu nhập hàng PDF tiếng Việt Unicode (ReportLab)
│
├── web/                          # Frontend SPA (React 19 + TypeScript 5.7 + Vite 6.4 + Tailwind v4)
│   ├── public/                   # sw.js (retailpilot-shell-v2, no-store navigate), manifest.webmanifest, icons/
│   ├── src/
│   │   ├── App.tsx               # Simplified IA routes + legacy redirects + RequireAuth
│   │   ├── main.tsx              # Mount React + đăng ký /sw.js?v=2 (updateViaCache: "none")
│   │   ├── lib/                  # api.ts, auth.tsx, workspace.tsx, copilot.tsx, notifications.tsx, planIntent.ts
│   │   ├── pages/                # 10 trang định tuyến chính (+ ForecastPage.tsx lưu giữ tham chiếu)
│   │   ├── components/           # 31 component (gồm 4 tab admin/* và 6 module copilot/* v3)
│   │   └── __tests__/            # 16 file Vitest + Testing Library (108 test cases)
│   └── dist/                     # Bản build production tĩnh phục vụ trực tiếp từ FastAPI
│
├── scripts/                      # Tiện ích vận hành (gồm rotate_security_keys.py xoay khóa & mã hóa lại POS an toàn)
├── docs/                         # Hướng dẫn sử dụng, kiến trúc & đặc tả thiết kế (superpowers/specs & plans)
├── cloudflare/                   # Cloudflare Edge Service Worker (retailpilot-edge)
├── deploy/                       # Caddyfile HTTPS + backup_postgres.sh (dump atomic, kiểm tra gzip -t, chuẩn LF)
├── Dockerfile & docker-compose.prod.yml  # Fail-fast POSTGRES_PASSWORD + tách riêng service scheduler đơn tiến trình
├── tests/                        # 8 file pytest kiểm thử lõi AI & toán học (71 tests)
└── tests_api/                    # 19 file pytest kiểm thử Backend SaaS, Copilot v3, Billing & Security (152 tests)
```

---

## 3. Lõi Trí tuệ Nhân tạo, Dự báo & Tối ưu Hóa (`retailpilot_ai/src/`)

Lõi tính toán hoàn toàn xác định (*deterministic*) và tách rời khỏi tầng LLM, bảo đảm mọi con số tồn kho, doanh thu dự báo và chia vốn đều kiểm chứng được:
- **Làm sạch, cắt PII & minh bạch phạm vi dữ liệu (`cleaner.py`, `planning_inputs.py`, `pos_sync_service.py`):** Chuẩn hóa số VN/US, 3 cờ kiểm toán tách bạch (`use_for_revenue`, `use_for_sku`, `use_for_profit`), loại bỏ cột PII khách hàng (tuân thủ Luật BVDLCN 91/2025/QH15), loại hóa đơn hủy (`status in {2, 5}`) và tổng hợp báo cáo chất lượng dữ liệu (`SyncDiagnostics`: bổ sung tỷ trọng doanh thu được phân tích `analyzed_revenue_share_pct`, cảnh báo chạm trần phân trang `KIOTVIET_MAX_PAGES` trên danh mục/hóa đơn/phiếu nhập và trạng thái lỗi `/purchaseorders` hiển thị trực tiếp trên `SyncDiagnosticsCard`).
- **Dự báo nhu cầu nhân quả Walk-forward (`forecasting.py`, `analytics.py`, `engine_adapter.py`):** Đánh giá cuốn chiếu không rò rỉ tương lai (*Zero-Selection-Leakage*) giữa 5 mô hình (`RF-Residual`, `RF-log1p`, `GBDT-L1`, `MA-3`, `Exp-Mean`) + *Auto-Fallback* theo từng SKU khi đủ `>= 6` tháng đầy đủ; lưu kèm `monthly_summary` trong `AnalysisSnapshot` để mọi biểu đồ so sánh doanh thu (`TB toàn kỳ`, `TB 3 tháng`, `Dự báo`) quy đổi cùng khung thời gian công bằng (*apples-to-apples*).
- **Tối ưu phân bổ vốn Google OR-Tools MIP (`optimizer.py`, `simulator.py`):** Tối đa hóa tổng lãi gộp mô phỏng theo giá vốn FIFO trong giới hạn `budget_vnd`, trừ sẵn hàng đang về từ phiếu tạm KiotViet, tuân thủ `pack_size` & `MOQ`, và tự động chặn nhập (`= 0`) mã có `Giá nhập >= Giá bán`.

---

## 4. Cơ sở dữ liệu (16 Bảng ORM) & Danh mục REST API (78 Operations)

### 4.1. 16 Bảng ORM (`api/models.py`)
1. `users` — Tài khoản (`owner`/`admin`/`staff`), `is_active`, cô lập `store_id`.
2. `stores` — Cửa hàng 1 chi nhánh, cấu hình ngân sách/chu kỳ mặc định, cài đặt AI (`ai_cloud_enabled`, `ai_mask_cost`).
3. `store_sku_overrides` — Ghi đè NCC, giá nhập, `pack_size`, `MOQ` riêng theo `(store_id, sku)`.
4. `subscriptions` — Trạng thái gói (`trialing`/`active`/`expired`), `is_lifetime`, `custom_ai_quota_monthly`, yêu cầu/lý do từ chối nâng cấp, `admin_note`.
5. `dataset_uploads` — Lịch sử các đợt đồng bộ KiotViet / Demo (`data_sha256`, `storage_dir`, `warnings_json`).
6. `analysis_snapshots` — Cache kết quả phân tích & dự báo (gồm `monthly_summary` trong `overview_json`).
7. `purchase_orders` — Đơn nhập `PO-xxxxx`, trạng thái đẩy/đối soát phiếu tạm KiotViet `kiotviet_po_sync_json` (`draft`/`completed`/`cancelled`, `previous_po_codes`).
8. `chat_sessions` — Phiên hội thoại Trợ lý AI v3 (`title`, `summary_text`, `is_pinned`).
9. `chat_messages` — Tin nhắn đa lượt kèm rich cards, tool steps, `feedback` (`up`/`down`) và trạng thái kiểm duyệt.
10. `copilot_action_proposals` — **Mới:** Đề xuất thao tác ghi 2 bước của AI (`pending`/`processing`/`confirmed`/`cancelled`/`expired`/`failed`) chống thực thi trùng.
11. `store_memories` — **Mới:** Bộ nhớ Quy tắc cửa hàng riêng do chủ tiệm thiết lập cho Trợ lý AI (tối đa 30 quy tắc/cửa hàng).
12. `copilot_audit_logs` — Nhật ký kiểm toán & đo token/độ trễ cho mọi lượt hỏi AI.
13. `password_reset_tokens` — Mã OTP 6 số băm HMAC-SHA256, hiệu lực 15 phút, dùng 1 lần.
14. `payment_transactions` — Sổ giao dịch VietQR & duyệt tay Admin (`external_tx_id` unique, `provider`, `amount_vnd`, `plan_code`, `status`).
15. `pos_connections` — Khóa API KiotViet mã hóa **Encrypt-then-MAC** (`CREDENTIAL_ENCRYPTION_KEY`), chi nhánh đích, cache NCC & chẩn đoán đồng bộ.
16. `admin_audit_logs` — **Mới:** Nhật ký kiểm toán mọi thao tác quản trị trên `/admin` (duyệt/từ chối/thu hồi gói, khóa/xóa tài khoản, cấp lại mật khẩu).

### 4.2. Danh mục 78 HTTP Operations trên 68 Đường dẫn (`/api/v1`)

| Nhóm Router | Số ops | Đường dẫn tiêu biểu & Tính năng chính |
| --- | :---: | --- |
| **Health** | 1 | `GET /api/v1/health` |
| **Auth** | 6 | `POST /register`, `/login`, `/logout`, `GET /me`, `POST /forgot-password`, `/reset-password` *(đều có rate-limit `429` + gửi OTP thật qua Resend)* |
| **Store & Billing** | 8 | `GET/PATCH /store`, `PATCH /store/sku-overrides`, `GET /pricing`, `GET /subscription`, `GET /subscription/vietqr` *(SVG offline)*, `GET /subscription/payments`, `POST /subscription/upgrade-request` |
| **Datasets** | 4 | `GET /datasets` *(+ `inspect-headers`, `upload`, `templates/{kind}` nội bộ)* |
| **Dashboard** | 3 | `GET /dashboard/summary`, `GET /inventory`, `GET /forecast` |
| **Orders** | 14 | `POST /orders/optimize`, `POST /orders/preview-export/{kiotviet-excel,pdf}`, `GET/POST /orders`, `GET/DELETE /orders/{id}` *(xóa an toàn đơn chưa đẩy KiotViet, `409` nếu đã đẩy)*, `POST /orders/{id}/push-kiotviet`, `POST /orders/{id}/reconcile-kiotviet`, `GET /orders/{id}/export/{kiotviet-excel,excel,pdf}`, `GET /orders/{id}/zalo-text`, `POST /orders/{id}/receive` |
| **Copilot v3** | 18 | `POST /copilot/ask`, `POST /copilot/ask/stream` *(SSE)*, `POST /copilot/simulate-budget`, `GET/POST /copilot/sessions`, `PATCH/DELETE /copilot/sessions/{id}`, `GET /copilot/sessions/{id}/messages`, `POST /copilot/messages/{id}/feedback`, `GET/POST/PATCH/DELETE /copilot/memories`, `GET /copilot/mentions`, `POST /copilot/actions/{uid}/{confirm,cancel}`, `GET /copilot/usage`, `GET /copilot/audit-logs` |
| **POS Sync** | 6 | `POST /pos-sync/discover`, `GET/PUT /pos-sync/config` *(chặn `use_test_mode=true`)*, `POST /pos-sync/test`, `POST /pos-sync/run`, `GET /pos-sync/progress` |
| **Webhooks** | 1 | `POST /webhooks/vietqr` *(fail-closed `503` nếu chưa cấu hình `PAYMENT_WEBHOOK_SECRET`)* |
| **Admin** | 17 | `GET /admin/overview`, `GET/POST /admin/users`, `PATCH/DELETE /admin/users/{id}`, `PATCH .../status`, `POST .../reset-password`, `DELETE /admin/stores/{id}`, `POST /admin/subscriptions/{id}/{activate,reject-upgrade,revoke}`, `PATCH .../quota`, `GET /admin/transactions`, `GET /admin/audit-logs`, `POST /admin/webhooks/simulate-vietqr`, `POST /admin/pos-sync/run-scheduled`, `GET /admin/cloudflare/health` |

---

## 5. Bảo mật Production & Hạ tầng Đã Triển khai (Cập nhật 25/11/2026)

### 5.1. Các lớp bảo mật P0 đã khóa và xác minh trực tiếp trên bản live
1. **Chống khởi động sai cấu hình (`APP_ENV=production` fail-fast):** `create_app()` từ chối khởi động nếu `JWT_SECRET` hoặc `CREDENTIAL_ENCRYPTION_KEY` yếu/mặc định (`< 32` ký tự), nếu `DATABASE_URL` còn chứa mật khẩu mẫu `change_me_strong_password`, nếu `EXPOSE_DEV_RESET_CODE=true`, hoặc nếu `COOKIE_SECURE=false` trên `https://`. Trong `docker-compose.prod.yml`, toàn bộ `${POSTGRES_PASSWORD:?...}` đều bắt buộc fail-fast (không còn fallback mặc định).
2. **Tách biệt khóa mã hóa & xoay khóa an toàn:** `JWT_SECRET` (256-bit) và `CREDENTIAL_ENCRYPTION_KEY` (256-bit) tách độc lập trong `.env`; toàn bộ kết nối KiotViet trong CSDL được mã hóa **Encrypt-then-MAC** và có sẵn script xoay khóa không mất dữ liệu [scripts/rotate_security_keys.py](scripts/rotate_security_keys.py) (tự sao lưu DB trước khi re-encrypt).
3. **Chặn chiếm tài khoản & brute-force:**
   - `EXPOSE_DEV_RESET_CODE=false` mặc định trên toàn hệ thống; quên mật khẩu gửi OTP thật qua **Resend REST API** (`RetailPilot AI <no-reply@tutorhub.id.vn>`), `dev_reset_code` luôn `null`.
   - `SlidingWindowRateLimiter` (`api/services/rate_limit.py`) giới hạn tần suất theo IP (`CF-Connecting-IP`/`X-Forwarded-For`) + tài khoản cho `/login`, `/register`, `/forgot-password`, `/reset-password` (HTTP `429` + `Retry-After`).
4. **Webhook thanh toán fail-closed:** `POST /api/v1/webhooks/vietqr` trả `503` khi `PAYMENT_WEBHOOK_SECRET` chưa cấu hình (chống giả mạo mở gói miễn phí); sẵn sàng xác thực `hmac.compare_digest` khi nối SePay/PayOS.
5. **Security headers & chống cache cũ sau deploy:**
   - Gắn `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `Strict-Transport-Security` (HSTS).
   - Ẩn hoàn toàn `/docs`, `/redoc`, `/openapi.json` (`404`) ở production.
   - Gắn `Cache-Control: no-cache, no-store, must-revalidate` cho `index.html`, `sw.js`, `manifest.webmanifest`; Service Worker nâng lên `retailpilot-shell-v2` đăng ký `/sw.js?v=2` với `updateViaCache: "none"`.
6. **Cứng hóa đóng gói Docker, Scheduler đa worker & Backup PostgreSQL:**
   - `docker-compose.prod.yml` đặt `POS_SYNC_SCHEDULER_ENABLED=false` trên container `app` (chạy `--workers 2`) và tách riêng container `scheduler` đơn tiến trình (`python -m api.services.pos_scheduler`), kết hợp khóa phân tán `pg_try_advisory_lock` để tránh chạy trùng đồng bộ KiotViet.
   - `deploy/backup_postgres.sh` (chuẩn LF) xuất trực tiếp ra tệp tạm `.sql`, kiểm tra khác rỗng (`-s`), nén & kiểm định toàn vẹn (`gzip -t`), đổi tên atomic (`mv`), dọn tệp tạm qua `trap` và chỉ dọn bản sao lưu cũ sau khi bản mới hợp lệ.
   - Đồng bộ đầy đủ `requirements-api.txt` (kế thừa `-r requirements.txt` + `uvicorn[standard]`) và `requirements-prod.txt` (bổ sung `httpx>=0.27.0`).

### 5.2. Trạng thái hạ tầng hiện tại vs Production VPS

| Thành phần | Trạng thái live hiện tại (`https://retailpilot.tutorhub.id.vn`) | Khuyến nghị khi mở rộng khách trả tiền |
| --- | --- | --- |
| **Máy chủ & CSDL** | Uvicorn trên máy chủ Windows cục bộ + Cloudflare Tunnel · SQLite bật `WAL` + `busy_timeout=10000` | Triển khai `docker-compose.prod.yml` lên VPS Linux + **PostgreSQL 16** + Caddy SSL + backup tự động kiểm định toàn vẹn (`deploy/backup_postgres.sh`) và diễn tập khôi phục định kỳ |
| **Lưu trữ tệp & AI** | **Cloudflare R2** (`retailpilot-uploads`) + **Workers AI (`llama-3.3-70b`)** + **AI Gateway** + **KV** | Giữ nguyên kiến trúc Cloudflare Edge hiện tại |
| **Email giao dịch** | **Đã chạy thật:** Resend REST API (`no-reply@tutorhub.id.vn`) | Tạo API key Resend riêng cho RetailPilot và cấu hình hộp thư hỗ trợ thật |
| **Thanh toán VietQR** | **Đã cấu hình TK thật:** Vietcombank (`BIN 970436`, duyệt tay 1 chạm trên `/admin`) | Khi lượng đơn tăng, gắn thêm webhook SePay/PayOS (`PAYMENT_WEBHOOK_SECRET`) để tự động mở gói |
| **Đồng bộ KiotViet đêm** | **Đã bật:** `POS_SYNC_SCHEDULER_ENABLED=true` (1 tiến trình, UTC+7) | Đã sẵn kiến trúc container `scheduler` độc lập + khóa `pg_try_advisory_lock` trong `docker-compose.prod.yml` khi chạy `--workers 2` trên VPS |

---

## 6. Kiểm thử Tự động & Xác minh Trực tiếp

| Tầng kiểm thử | Quy mô hiện có | Kết quả xác minh gần nhất (25/11/2026) |
| --- | --- | --- |
| **Lõi AI & Toán học (`tests/`)** | **8 file — 71 tests** | **71/71 pass (100%)** — làm sạch, cắt PII, kiểm định chống leakage (`test_forecasting_leakage.py`), OR-Tools MIP, FIFO, Copilot lõi. |
| **Backend SaaS, Copilot v3, Billing & Security (`tests_api/`)** | **20 file — 156 tests** | **156/156 pass (100%)** — tổng cộng **227/227 pytest pass (0 failed)** trên toàn repo, bao gồm bộ mới `test_five_customer_value_features.py` (4/4 pass: Daily Action Center, Morning Digest preview/send-test/idempotency, `POST /orders/compare-budgets`, `GET /dashboard/impact`). |
| **Frontend SPA (`web/src/__tests__/`)** | **17 file — 113 tests** | `tsc --noEmit`: **0 lỗi**; **17/17 file · 113/113 tests pass (100%)** (gồm bộ mới `five-customer-value-features.test.tsx` 5/5 pass cho Daily Action Center, Morning Digest, BudgetComparisonCard, OverstockReleasePanel và ImpactReportCard); `vite build` thành công (`index-Chq5qHH8.js`, `index-lHsuUZjh.css`). |
| **Xác minh Live trên `https://retailpilot.tutorhub.id.vn/`** | API + Production Bundle | `GET /api/v1/health` (`200`, đủ 5 security headers), `GET /` (`no-store`, trỏ đúng bundle `index-Chq5qHH8.js` & `index-lHsuUZjh.css`), `/docs` (`404`), `POST /api/v1/pos-sync/demo` (`404`), `POST /api/v1/webhooks/vietqr` (`503`), `GET /api/v1/pricing` (`200`). |

---

## 7. Hướng dẫn Khởi chạy & Lộ trình Thương mại hóa

### 7.1. Khởi chạy cục bộ & kiểm thử nhanh
```powershell
# 1. Build frontend
cd retailpilot_ai\web
npm install
npm run build

# 2. Chạy server FastAPI (phục vụ cả REST API, SPA dist/ và lịch đồng bộ đêm)
cd ..
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

# 3. Chạy kiểm thử tự động
python -m pytest tests tests_api -q
cd web && npx tsc --noEmit && npx vitest run
```

### 7.2. Triển khai Production lên VPS (Docker + PostgreSQL 16 + Caddy)
```bash
cd retailpilot_ai
cp .env.example .env   # Điền APP_ENV=production, JWT_SECRET, CREDENTIAL_ENCRYPTION_KEY, DATABASE_URL, Resend, VietQR, Cloudflare/LLM
docker compose -f docker-compose.prod.yml up -d --build
```

### 7.3. Lộ trình bước tiếp theo để bán rộng rãi
1. **Triển khai chính thức lên VPS + PostgreSQL 16** (loại bỏ phụ thuộc máy cá nhân & SQLite) kèm giám sát uptime/lỗi (Sentry/Healthcheck).
2. **Chạy Paid Pilot với 3–5 tiệm tạp hóa/siêu thị mini 1 chi nhánh dùng KiotViet thật** để tinh chỉnh thêm các trường hợp đặc thù (đơn vị quy đổi thùng/lẻ, combo, hàng ngừng bán).
3. **Mở rộng B2B (Giai đoạn 2):** Khi hướng tới chuỗi nhiều chi nhánh/doanh nghiệp, bổ sung mô hình đa chi nhánh dưới 1 tài khoản chủ chuỗi, thông tin xuất hóa đơn GTGT (VAT) và nâng trần phân trang đồng bộ KiotViet cho danh mục > 5.000 SKU/hóa đơn mỗi tháng.
