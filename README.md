<div align="center">

<img src="web/public/icons/icon-512.svg" alt="RetailPilot AI Logo" width="76" />

# RETAILPILOT AI

**Nền tảng SaaS KiotViet-First ứng dụng Trí tuệ Nhân tạo & Quy hoạch tuyến tính hỗ trợ chủ tiệm tạp hóa, siêu thị mini ra quyết định nhập hàng, quản lý tồn kho và tối ưu vốn lưu động.**

[![Live App](https://img.shields.io/badge/Live%20App-retailpilot.tutorhub.id.vn-0F7B4F?style=flat-square&logo=googlechrome&logoColor=white)](https://retailpilot.tutorhub.id.vn)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)](requirements-prod.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi&logoColor=white)](api/main.py)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)](web/package.json)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?style=flat-square&logo=typescript&logoColor=white)](web/package.json)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-v4-06B6D4?style=flat-square&logo=tailwindcss&logoColor=white)](web/package.json)
[![OR-Tools](https://img.shields.io/badge/Google%20OR--Tools-9.11%2B-EA4335?style=flat-square&logo=google&logoColor=white)](src/optimizer.py)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](docker-compose.prod.yml)
[![Cloudflare Workers AI](https://img.shields.io/badge/Cloudflare-Workers%20AI-F38020?style=flat-square&logo=cloudflare&logoColor=white)](cloudflare/worker.js)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)](docker-compose.prod.yml)

[Live App](https://retailpilot.tutorhub.id.vn) •
[Bài toán](#bài-toán--giá-trị-cốt-lõi) •
[Tính năng](#tính-năng-cốt-lõi) •
[Giao diện](#giao-diện-sản-phẩm-thực-tế) •
[Kiến trúc](#kiến-trúc-hệ-thống) •
[Công nghệ](#công-nghệ-sử-dụng) •
[Khởi chạy](#khởi-chạy-cục-bộ) •
[Triển khai](#triển-khai-production) •
[Tài liệu](#tài-liệu-liên-quan)

<br />

<img src="docs/screenshots/01-landing.png" alt="RetailPilot AI — Trang giới thiệu & Gợi ý nhập hàng" width="100%" />

</div>

---

## Bài toán & Giá trị cốt lõi

> **KiotViet giúp chủ tiệm quản lý việc kinh doanh hằng ngày. RetailPilot AI giúp chủ tiệm quyết định nên nhập hàng gì, nhập bao nhiêu và chia đúng số vốn đang có.**

Chủ tiệm tạp hóa và siêu thị mini độc lập thường có hàng trăm đến hàng nghìn mã hàng (SKU), nhưng quyết định nhập hàng hằng tuần vẫn dựa vào cảm tính hoặc ghi tay — dễ dẫn đến **đứt hàng món bán chạy** trong khi **vốn bị chôn vào hàng tồn chậm**.

| Thách thức thực tế | Giải pháp RetailPilot AI | Giá trị cho chủ tiệm |
| --- | --- | --- |
| Ghi nhận hóa đơn rời rạc, khó tự tính tốc độ bán và ngày đủ bán từng SKU | Đồng bộ 2 chiều KiotViet (kéo 12 tháng lịch sử + tự đồng bộ tăng dần hằng đêm) & chẩn đoán chất lượng dữ liệu | Không cần nhập tay lại sổ sách; phát hiện ngay mặt hàng thiếu giá vốn hoặc hóa đơn hủy |
| Vốn nhập hàng giới hạn, không biết nên ưu tiên món nào khi thiếu nhiều mặt hàng cùng lúc | Bộ giải quy hoạch nguyên **Google OR-Tools MIP** theo vốn thực có, quy cách kiện (Pack), MOQ, Lead Time & hàng đang về | Chia đúng ngân sách hiện có (Tiết kiệm / Cân bằng / Mở rộng / Tùy chỉnh) để tối đa lãi gộp & giảm rủi ro hết hàng |
| Mất thời gian tổng hợp đơn và gửi từng nhà cung cấp qua Excel hoặc Zalo | Tách đơn tự động theo từng nhà cung cấp, xuất Excel/ZIP chuẩn KiotViet, PDF và mẫu tin nhắn Zalo 1 chạm | Chốt đơn và tạo phiếu nhập tạm trực tiếp lên KiotViet trong vài phút |
| Số liệu tồn kho phức tạp, khó hỏi nhanh các tình huống *"nếu tăng/giảm vốn thì sao?"* | **Trợ lý AI Agentic v3** gắn trực tiếp công cụ truy vấn tồn kho & mô phỏng ngân sách theo thời gian thực | Hỏi tiếng Việt tự nhiên có trích xuất số liệu thật của cửa hàng, hỗ trợ ẩn giá vốn bảo mật |

---

## Tính năng cốt lõi

### 1. Kết nối KiotViet 2 chiều & Đồng bộ tự động (`/app/connect`, `/app/settings`)
- Xác thực kết nối KiotViet 3 bước, chọn đích danh **1 chi nhánh** hoạt động, hoặc trải nghiệm ngay với **Chế độ dữ liệu tạp hóa mẫu (7,5 tháng)** chỉ bằng 1 chạm (không trừ ngày dùng thử).
- Tự động kéo lịch sử hóa đơn 12 tháng khi mới kết nối và đồng bộ tăng dần 14 ngày mỗi đêm theo giờ Việt Nam (`UTC+7`) qua dịch vụ `scheduler` có PostgreSQL advisory lock.
- Tự động chẩn đoán dữ liệu: lọc hóa đơn đã hủy, thống kê mặt hàng thiếu giá vốn, mặt hàng chưa phát sinh bán và tỷ trọng doanh thu được bao phủ.

### 2. Dự báo nhu cầu ML Zero-Leakage (`src/forecasting.py`)
- Bộ lọc nhân quả ngăn rò rỉ dữ liệu tương lai, tách đơn vị tính đồng nhất và loại trừ kỳ đứt hàng.
- Kiểm thử chéo theo thời gian (*walk-forward*) giữa nhiều mô hình (Random Forest, Residual GBDT, Moving Average, Exponential Mean) theo MAE/WAPE và tự động fallback an toàn cho từng SKU.
- Xuất dự báo đa khung thời gian **`7 ngày / 14 ngày / 30 ngày`** hiển thị trực tiếp trên biểu đồ so sánh doanh thu (`TB toàn kỳ · TB 3 tháng · Dự báo`).

### 3. Tối ưu phân bổ vốn bằng Google OR-Tools MIP (`src/optimizer.py`, `/app/orders`)
- Tối ưu 2 pha theo biên lợi nhuận gộp và số lượng bổ sung trong giới hạn vốn, tôn trọng **bội số kiện (Pack)**, **số lượng đặt tối thiểu (MOQ)**, **Lead Time**, trừ sẵn **hàng đang về**, tính giá vốn **FIFO** và tự chặn mặt hàng lỗ (`giá nhập ≥ giá bán`).
- Giao diện lập đơn với các mức vốn gợi ý (**Tiết kiệm / Cân bằng / Mở rộng / Số vốn khác**), modal **`So sánh các mức vốn`**, nút **`Bỏ chọn`** kèm Hoàn tác và chỉnh sửa số lượng trực tiếp theo từng mặt hàng.
- Tab **`Lịch sử đơn nhập`** theo dõi trọn vòng đời (`Đã chốt · Chưa tạo phiếu KiotViet` → `Đã tạo phiếu KiotViet` → đối soát phiếu hủy trên KiotViet / đánh dấu đã nhận hàng), xuất **Excel / ZIP** chuẩn KiotViet, **PDF** và sao chép tin nhắn **Zalo** theo từng nhà cung cấp.

### 4. Quản lý hàng hóa & Công cụ tính giá xả hàng (`/app/products`)
- 5 thẻ lọc trạng thái thống nhất (`Tất cả`, `Sắp hết`, `Tồn nhiều`, `Ổn định`, `Chờ nhập`), tìm kiếm nhanh theo tên/mã SKU, lọc theo nhà cung cấp và sắp xếp theo số ngày đủ bán hoặc vốn tồn.
- Ngăn chi tiết sản phẩm tích hợp công cụ **`Tính giá xả hàng`** (tính lãi trên mỗi đơn vị và điểm hòa vốn cho hàng tồn chậm).

### 5. Trợ lý AI Agentic v3 (`/app/assistant`)
- Phản hồi streaming SSE thời gian thực, hỗ trợ nhắc **`@mặt hàng / @nhà cung cấp`** và lưu **Quy tắc cửa hàng** (`store_memories`).
- Bắt buộc đối chiếu tồn kho, lịch sử bán và danh mục KiotViet qua tool-calling ở cả **Chế độ thông minh** và **Chế độ cơ bản**, đồng bộ đồng hồ thực tế Việt Nam (`UTC+7`), có xác nhận 2 bước cho hành động chỉnh sửa và tùy chọn **`Ẩn giá vốn`** trước khi gửi prompt.
- Hàng rào kiểm soát đầu vào (`api/services/copilot_security.py`) giữ cuộc hội thoại tập trung đúng phạm vi vận hành bán lẻ.

### 6. Vận hành thương mại SaaS (`/app/settings`, `/app/checkout`, `/help`, `/admin`)
- **`Cài đặt` 5 mục gọn gàng:** `Thông tin cá nhân`, `Mật khẩu & bảo mật`, `Thiết bị đăng nhập`, `Thông tin cửa hàng`, `Kết nối KiotViet`, cùng cài đặt `Trợ lý AI`, `Bản tin sáng qua Email` và `Gói cước & hỗ trợ`.
- **Thanh toán VietQR (`/app/checkout`):** sinh mã chuyển khoản đúng nội dung đối soát, hỗ trợ hủy đơn đang chờ để đổi gói và theo dõi trạng thái kích hoạt gói.
- **Trung tâm trợ giúp & Pháp lý:** `/help`, `/terms`, `/privacy`, `/refund-policy` viết thuần Việt rõ ràng; cùng **Admin Portal `/admin` 10 mục** quản trị gói cước, cửa hàng, giao dịch VietQR, AI quota, logs và hỗ trợ.

---

## Giao diện sản phẩm thực tế

### Tổng quan cửa hàng & Dự báo doanh thu (`/app`)

<img src="docs/screenshots/02-dashboard.png" alt="Tổng quan cửa hàng RetailPilot AI" width="100%" />

### Phân hệ vận hành chính

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/03-orders.png">
        <img src="docs/screenshots/03-orders.png" alt="Lập đơn nhập hàng & tối ưu vốn" width="100%" />
      </a>
      <br />
      <sub><strong>Nhập hàng &amp; Chia vốn tối ưu (<code>/app/orders</code>):</strong> Chọn ngân sách Tiết kiệm / Cân bằng / Mở rộng, chỉnh số lượng trực tiếp, theo dõi lãi gộp dự kiến và tách đơn theo nhà cung cấp.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/screenshots/04-products.png">
        <img src="docs/screenshots/04-products.png" alt="Phân tích hàng hóa & cảnh báo sắp hết" width="100%" />
      </a>
      <br />
      <sub><strong>Hàng hóa &amp; Tồn kho (<code>/app/products</code>):</strong> Phân loại tức thì hàng Sắp hết, Tồn nhiều, Chờ nhập; cảnh báo số ngày đủ bán và hỗ trợ tính giá xả hàng.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/05-assistant.png">
        <img src="docs/screenshots/05-assistant.png" alt="Trợ lý AI Agentic v3" width="100%" />
      </a>
      <br />
      <sub><strong>Trợ lý AI Agentic v3 (<code>/app/assistant</code>):</strong> Trả lời bằng dữ liệu thật của cửa hàng, gợi ý hỏi tiếp theo, nhắc <code>@sản phẩm</code>, Quy tắc cửa hàng và chế độ Ẩn giá vốn.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="docs/screenshots/06-pricing.png">
        <img src="docs/screenshots/06-pricing.png" alt="Bảng giá các gói dịch vụ" width="100%" />
      </a>
      <br />
      <sub><strong>Bảng giá SaaS (<code>/pricing</code>):</strong> Dùng thử 14 ngày không cần thẻ, linh hoạt Gói tháng và Gói năm, thanh toán VietQR minh bạch.</sub>
    </td>
  </tr>
</table>

---

## Kiến trúc hệ thống

### 1. Kiến trúc triển khai SaaS Production

```mermaid
flowchart LR
    Browser["Chủ tiệm & Admin - React 19 SPA"] -->|"HTTPS / TLS"| Caddy["Caddy 2 - Reverse Proxy"]
    Caddy -->|"REST API & SSE"| App["FastAPI + Uvicorn - App Container"]
    App --> Core["Lõi AI Python - src/forecasting & OR-Tools MIP"]
    App <-->|"SQLAlchemy + Advisory Lock"| PG[("PostgreSQL 16")]
    Scheduler["Scheduler Container - Sync đêm & Email"] <-->|"PostgreSQL Advisory Lock"| PG
    Backup["Backup Container - pg_dump hằng ngày"] -->|"Lưu trữ snapshot"| PG
    App <-->|"OAuth2 / API KiotViet"| KiotViet["KiotViet Open API"]
    Scheduler -->|"Đồng bộ tăng dần 14 ngày"| KiotViet
    App -->|"OpenAI-compat JSON/SSE"| CF["Cloudflare Workers AI Gateway"]
    App -->|"Email OTP & Bản tin sáng"| Email["Resend Email & VietQR"]
    Scheduler -->|"Bản tin sáng & Cảnh báo"| Email
```

### 2. Kiến trúc lõi ra quyết định AI & Bảo mật dữ liệu

![Kiến trúc lõi ra quyết định AI RetailPilot](docs/architecture/retailpilot-ai-architecture.png)

> Xem mô tả kỹ thuật chi tiết từng tầng xử lý tại [docs/architecture/retailpilot-ai-architecture.md](docs/architecture/retailpilot-ai-architecture.md).

---

## Công nghệ sử dụng

| Tầng hệ thống | Công nghệ & Phiên bản chính | Vai trò |
| --- | --- | --- |
| **Frontend SPA** | `React 19`, `TypeScript 5.7`, `Vite 6.2`, `Tailwind CSS v4`, `TanStack Query 5.66`, `React Router 7.2`, `Recharts 2.15`, `Lucide React` | Giao diện web đa trang (Desktop & Mobile), biểu đồ doanh thu, quản trị gói cước |
| **Backend API** | `Python 3.12`, `FastAPI >= 0.115`, `Uvicorn`, `SQLAlchemy >= 2.0`, `Pydantic v2`, `PyJWT`, `bcrypt`, `httpx`, `ReportLab` | Xác thực JWT + cookie HttpOnly, RBAC, streaming SSE, xuất PDF/Excel/ZIP, đồng bộ POS |
| **Lõi AI & Tối ưu** | `pandas >= 2.2`, `numpy >= 2.0`, `scikit-learn >= 1.5`, `Google OR-Tools >= 9.11`, `openpyxl >= 3.1` | Làm sạch hóa đơn, dự báo ML Zero-Leakage, giải bài toán MIP chia vốn nhập hàng |
| **LLM Edge Gateway** | `Cloudflare Workers AI` ([cloudflare/worker.js](cloudflare/worker.js)) + Guardrail cục bộ | Điều phối Trợ lý AI với kiểm soát phạm vi bán lẻ, ẩn giá vốn & chống lỗi UTF-8 streaming |
| **Cơ sở dữ liệu & Infra** | `PostgreSQL 16` (`psycopg >= 3.2`) / `SQLite` (local), `Docker Compose`, `Caddy 2 Alpine`, `AWS EC2` | Lưu trữ multi-tenant tách biệt theo cửa hàng, TLS tự động, scheduler & backup hằng ngày |
| **Kiểm thử** | `pytest`, `Vitest`, `Testing Library`, `Playwright` | Kiểm thử unit lõi AI, API endpoints, luồng giao diện React & E2E trình duyệt |

---

## Cấu trúc dự án

```text
retailpilot_ai/
├── api/                    # FastAPI Backend (routers, services, models, schemas, auth, DB)
│   ├── routers/            # 14 router modules: auth, pos_sync, dashboard, orders, copilot, billing, admin...
│   └── services/           # Business logic, Agentic Copilot, KiotViet sync, VietQR, email, rate limit
├── src/                    # Lõi xử lý dữ liệu & AI thuần Python
│   ├── cleaner.py          # Làm sạch hóa đơn, cắt bỏ PII, chuẩn hóa đơn vị & chống trùng
│   ├── planning_inputs.py  # Đối chiếu chéo 3 nguồn dữ liệu (Hóa đơn, Tồn kho, NCC)
│   ├── analytics.py        # Tổng hợp doanh thu, biên lãi, phân tầng ABC & bất thường
│   ├── forecasting.py      # Dự báo ML Zero-Leakage & chọn mô hình theo walk-forward
│   ├── optimizer.py        # Bộ giải 2 pha Google OR-Tools MIP (FIFO, Pack, MOQ, chặn lỗ)
│   ├── simulator.py        # Mô phỏng A/B & chỉnh tay mềm theo ngân sách
│   └── copilot.py          # Bộ suy luận định lượng cục bộ & cấu hình cổng LLM
├── web/                    # React 19 + TypeScript + Vite SPA
│   ├── src/pages/          # Landing, Pricing, Home, Orders, Products, Copilot, Settings, Checkout, Help, Legal, Admin
│   └── src/components/     # Design system, biểu đồ, ngăn chi tiết, Copilot composer & Admin tabs
├── cloudflare/             # Cloudflare Edge Worker cho LLM AI Gateway & hướng dẫn deploy
├── deploy/                 # AWS EC2 bootstrap, deploy_to_ec2.ps1, Caddyfile, backup PostgreSQL
├── docs/                   # Kiến trúc hệ thống, ảnh màn hình, hướng dẫn sử dụng & tài liệu nhóm
├── scripts/                # Tiện ích xoay key, backup/migrate DB, tạo dữ liệu mẫu & Playwright E2E
├── data/                   # Bộ dữ liệu mẫu minh họa chuẩn KiotViet
├── tests/                  # 8 bộ test lõi phân tích, dự báo & tối ưu (src/)
├── tests_api/              # 22 bộ test API, bảo mật, billing & agentic copilot (api/)
├── tests_e2e/              # 2 bộ test E2E tích hợp toàn luồng
├── app.py                  # Nguyên mẫu Streamlit ban đầu (giữ làm tài liệu đối chiếu)
├── Dockerfile              # Multi-stage Docker build (Node 22 build web + Python 3.12 runtime)
└── docker-compose.prod.yml # 5 services production: db, app, scheduler, caddy, backup
```

---

## Khởi chạy cục bộ

### Chạy trọn bộ trên 1 cổng với SQLite (khuyên dùng)

```powershell
# 1. Tạo cấu hình local (chạy ngay với SQLite + email in ra console)
cd retailpilot_ai
Copy-Item .env.example .env

# 2. Cài đặt phụ thuộc backend Python
python -m pip install -r requirements-api.txt

# 3. Cài đặt & build giao diện React 19 SPA
cd web
npm install
npm run build

# 4. Khởi chạy FastAPI (phục vụ cả REST API lẫn web/dist)
cd ..
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Truy cập ứng dụng tại `http://127.0.0.1:8000` *(khi `APP_ENV=development` có thêm Swagger UI tại `/docs`; ở `APP_ENV=production` hệ thống tự động ẩn `/docs`)*.

### Chế độ phát triển Frontend HMR (tùy chọn)

Khi sửa code giao diện trong `web/src/`, chạy song song Vite dev server ở cửa sổ terminal thứ hai để tự tải lại tức thì (mọi request `/api` được proxy sang port `8000` theo [web/vite.config.ts](web/vite.config.ts)):

```powershell
cd retailpilot_ai/web
npm run dev
# Mở http://127.0.0.1:5173
```

---

## Kiểm tra cú pháp & Kiểm thử tự động

```powershell
# 1. Kiểm tra cú pháp Backend & Lõi AI
cd retailpilot_ai
python -m py_compile api/main.py api/routers/*.py api/services/*.py src/*.py

# 2. Chạy test Backend & Lõi AI (8 file tests/ + 22 file tests_api/)
python -m pytest tests tests_api -q

# 3. Kiểm tra TypeScript, Vitest (18 file test) & Build Frontend
cd web
npx tsc --noEmit
npx vitest run
npm run build
```

---

## Triển khai Production

Hệ thống production chạy trên **AWS EC2** với 5 container độc lập định nghĩa trong [docker-compose.prod.yml](docker-compose.prod.yml):
1. **`db`** (`postgres:16-alpine`): Cơ sở dữ liệu PostgreSQL chính.
2. **`app`**: FastAPI Uvicorn đa worker (`POS_SYNC_SCHEDULER_ENABLED=false`).
3. **`scheduler`**: Dịch vụ nền chạy đồng bộ KiotViet ban đêm, retry email và gửi bản tin sáng, dùng PostgreSQL advisory lock tránh chạy trùng.
4. **`caddy`** (`caddy:2-alpine`): Reverse proxy + tự động cấp & gia hạn chứng chỉ HTTPS theo [deploy/Caddyfile](deploy/Caddyfile).
5. **`backup`**: Sao lưu database tự động hằng ngày qua [deploy/backup_postgres.sh](deploy/backup_postgres.sh).

Triển khai nhanh từ Windows PowerShell:

```powershell
cd retailpilot_ai
.\deploy\deploy_to_ec2.ps1 -Ec2Host <EC2_PUBLIC_IP> -KeyPath "$env:USERPROFILE\Downloads\retailpilot-sg.pem"
```

> Xem chi tiết thiết lập EC2, biến môi trường, Cloudflare Worker và xoay khóa bảo mật tại [deploy/AWS_EC2_DEPLOY_GUIDE.md](deploy/AWS_EC2_DEPLOY_GUIDE.md) và [cloudflare/README.md](cloudflare/README.md). Khi cần xoay `JWT_SECRET` / `CREDENTIAL_ENCRYPTION_KEY` trên SQLite, sử dụng [scripts/rotate_security_keys.py](scripts/rotate_security_keys.py).

---

## Tài liệu liên quan

| Tài liệu | Đối tượng | Liên kết |
| --- | --- | --- |
| **Hướng dẫn định hướng & làm việc nhóm** | Tech Lead & thành viên phát triển | [docs/TEAMMATE_GUIDE.md](docs/TEAMMATE_GUIDE.md) |
| **Hướng dẫn sử dụng cho chủ cửa hàng (Markdown & PDF)** | Chủ tiệm tạp hóa / siêu thị mini | [HUONG_DAN_SU_DUNG_RETAILPILOT_AI.md](docs/user-guide/HUONG_DAN_SU_DUNG_RETAILPILOT_AI.md) • [PDF](docs/user-guide/HUONG_DAN_SU_DUNG_RETAILPILOT_AI.pdf) |
| **Hướng dẫn triển khai AWS EC2 Production** | DevOps / người vận hành server | [deploy/AWS_EC2_DEPLOY_GUIDE.md](deploy/AWS_EC2_DEPLOY_GUIDE.md) |
| **Tài liệu kiến trúc hệ thống** | Kỹ sư phần mềm & Hội đồng đánh giá | [docs/architecture/retailpilot-ai-architecture.md](docs/architecture/retailpilot-ai-architecture.md) |
| **Cấu hình Cloudflare Workers AI Gateway** | Tích hợp AI Edge | [cloudflare/README.md](cloudflare/README.md) |
| **Báo cáo hiện trạng & báo cáo toàn diện hệ thống** | Ban giám khảo / Kiểm toán kỹ thuật | [BAO_CAO_HIEN_TAI_RETAILPILOT_AI.md](BAO_CAO_HIEN_TAI_RETAILPILOT_AI.md) • [BAO_CAO_TOAN_DIEN_RETAILPILOT_AI.md](BAO_CAO_TOAN_DIEN_RETAILPILOT_AI.md) |
| **Đánh giá KiotViet & Khả năng thương mại hóa** | Nghiên cứu thị trường & sản phẩm | [docs/DANH_GIA_KIOTVIET_VA_KHA_NANG_THUONG_MAI_2026-11-25.md](docs/DANH_GIA_KIOTVIET_VA_KHA_NANG_THUONG_MAI_2026-11-25.md) |

---

<div align="center">

**RETAILPILOT AI** — *AI IN ECONOMICS 2026*  
Live Platform: [https://retailpilot.tutorhub.id.vn](https://retailpilot.tutorhub.id.vn)

</div>
