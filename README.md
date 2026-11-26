# RETAILPILOT AI

Nền tảng SaaS **KiotViet-First** hỗ trợ ra quyết định nhập hàng, quản lý tồn kho và tối ưu vốn lưu động ứng dụng Trí tuệ Nhân tạo dành cho tiệm tạp hóa, siêu thị mini và cửa hàng bán lẻ độc lập (1 chi nhánh).

> **KiotViet giúp chủ tiệm quản lý việc kinh doanh hằng ngày. RetailPilot AI giúp chủ tiệm quyết định nên nhập hàng gì, nhập bao nhiêu và chia đúng số vốn đang có.**

---

## 1. Tính năng cốt lõi

- **Kết nối KiotViet 2 chiều & Đồng bộ tự động:** Xác thực 3 bước chọn đích danh 1 chi nhánh, hoặc dùng thử dữ liệu mẫu 1 chạm (`/app/connect`); kéo lịch sử hóa đơn 12 tháng (và tự đồng bộ tăng dần 14 ngày mỗi đêm theo giờ UTC+7), tự chẩn đoán chất lượng dữ liệu (mặt hàng thiếu giá vốn, tỷ trọng doanh thu bao phủ, lọc hóa đơn hủy).
- **Tổng quan & Báo cáo biến động vốn (`/app`):** Khối **`Việc cần làm hôm nay`**, top 4 mặt hàng sắp hết hàng cần ưu tiên, dự báo nhu cầu (`7 / 14 / 30 ngày`), biểu đồ so sánh doanh thu (`TB toàn kỳ · TB 3 tháng · Dự báo`), cảnh báo khi dữ liệu đồng bộ cũ quá 24 giờ hoặc hết hạn gói (`Gia hạn để lên đơn nhập`).
- **Nhập hàng, So sánh phương án vốn & Vòng đời đơn KiotViet (`/app/orders`):** Tối ưu phân bổ vốn bằng **Google OR-Tools MIP** (FIFO, quy cách đóng gói, số lượng đặt tối thiểu, trừ sẵn hàng đang về, chặn mặt hàng giá nhập ≥ giá bán); thanh chọn vốn gọn kèm modal **`So sánh các mức vốn`**, nút **`Bỏ chọn`** (có Hoàn tác), ngăn chi tiết chỉnh số lượng trực tiếp; tab `Lịch sử đơn nhập` phân biệt rõ `Đã chốt · Chưa tạo phiếu KiotViet` và `Đã tạo phiếu KiotViet`, đối soát phiếu đã hủy trên KiotViet, đánh dấu đã nhận hàng, xuất Excel/ZIP chuẩn KiotViet, PDF và sao chép Zalo theo nhà cung cấp.
- **Hàng hóa & Công cụ tính giá xả hàng (`/app/products`):** 5 bộ lọc KPI thống nhất (`Tất cả`, `Sắp hết`, `Tồn nhiều`, `Đang có hàng về`, `Thiếu giá vốn`), chi tiết hàng hóa kèm **`Tính giá xả hàng`** (lãi/đơn vị & điểm hòa vốn).
- **Trợ lý AI Agentic v3 (`/app/assistant`):** Streaming SSE thời gian thực, nhắc `@` mặt hàng/nhà cung cấp, bắt buộc đối chiếu dữ liệu kho & danh mục KiotViet thực tế ở cả chế độ thông minh và chế độ cơ bản (không bịa số/tên hàng), Quy tắc cửa hàng (`store_memories`), xác nhận 2 bước và chế độ **`Ẩn giá vốn`**.
- **Cài đặt 5 mục gọn gàng, Thanh toán VietQR, Bản tin sáng & Quản trị (`/app/settings`, `/app/checkout`, `/help`, `/admin`):**
  - `Cài đặt` gộp thành **5 mục**: `Kết nối KiotViet` (kèm chẩn đoán dữ liệu), `Cửa hàng & bản tin` (kèm `Mức dự phòng sức bán mặc định` & `Bản tin nhập hàng buổi sáng`), `Trợ lý AI`, `Tài khoản & bảo mật` (kèm tự xóa tài khoản thu gọn), `Gói cước & hỗ trợ` (kèm phiếu hỗ trợ).
  - `/app/checkout`: chỉ tạo đơn thanh toán VietQR khi bấm **`Tạo mã thanh toán VietQR`**, có nút **`Hủy đơn & chọn gói khác`** (và nút **`Hủy đơn`** ngay trên banner đơn đang chờ), hiển thị đầy đủ STK & nội dung chuyển khoản không bị cắt chữ.
  - Trung tâm trợ giúp `/help`, trang pháp lý (`/terms`, `/privacy`, `/refund-policy`) viết thuần Việt cho chủ tiệm, và **Admin Portal `/admin` 10 mục**.

---

## 2. Khởi chạy cục bộ

```powershell
# 1. Tạo cấu hình local (chạy ngay với SQLite + email console)
cd retailpilot_ai
Copy-Item .env.example .env

# 2. Cài đặt phụ thuộc backend
python -m pip install -r requirements-api.txt

# 3. Cài đặt & build giao diện React 19 SPA
cd web
npm install
npm run build

# 4. Chạy máy chủ FastAPI (phục vụ cả REST API lẫn giao diện web/dist)
cd ..
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Truy cập cục bộ: `http://127.0.0.1:8000` *(chế độ `APP_ENV=development` có thêm Swagger tại `/docs`; trên `APP_ENV=production` tự động ẩn `/docs`)*.

---

## 3. Kiểm tra cú pháp & Kiểm thử tự động

```powershell
# Kiểm tra cú pháp Backend & Lõi AI
cd retailpilot_ai
python -m py_compile api/main.py api/routers/*.py api/services/*.py src/*.py

# Chạy toàn bộ test Backend & Lõi AI (8 file trong tests/ + 23 file trong tests_api/)
python -m pytest tests tests_api -q

# Kiểm tra TypeScript, Vitest (18 file test) & Build Frontend
cd web
npx tsc --noEmit
npx vitest run
npm run build
```

---

## 4. Triển khai Production (AWS EC2 + Docker Compose + PostgreSQL 16 + Caddy)

Xem hướng dẫn chi tiết từng bước tại [deploy/AWS_EC2_DEPLOY_GUIDE.md](deploy/AWS_EC2_DEPLOY_GUIDE.md). Lệnh triển khai nhanh từ Windows:

```powershell
cd retailpilot_ai
.\deploy\deploy_to_ec2.ps1 -Ec2Host <EC2_PUBLIC_IP> -KeyPath "$env:USERPROFILE\Downloads\retailpilot-sg.pem"
```

*(Trong [docker-compose.prod.yml](docker-compose.prod.yml), `app` chạy Uvicorn đa worker với `POS_SYNC_SCHEDULER_ENABLED=false`; lịch đồng bộ đêm, retry email và cảnh báo tồn thấp chạy ở dịch vụ `scheduler` riêng kèm PostgreSQL advisory lock; backup tự động qua [deploy/backup_postgres.sh](deploy/backup_postgres.sh); SSL tự động qua [deploy/Caddyfile](deploy/Caddyfile). Để xoay khóa `JWT_SECRET` / `CREDENTIAL_ENCRYPTION_KEY` trên SQLite, dùng `python scripts/rotate_security_keys.py`).*

---

## 5. Tài liệu liên quan

- **Hướng dẫn định hướng & làm việc nhóm (cho Lead & đồng đội):** [docs/TEAMMATE_GUIDE.md](docs/TEAMMATE_GUIDE.md)
- **Hướng dẫn Deploy AWS EC2 Production:** [deploy/AWS_EC2_DEPLOY_GUIDE.md](deploy/AWS_EC2_DEPLOY_GUIDE.md)
- **Báo cáo hiện trạng chi tiết:** [BAO_CAO_HIEN_TAI_RETAILPILOT_AI.md](BAO_CAO_HIEN_TAI_RETAILPILOT_AI.md)
- **Kiến trúc hệ thống:** [docs/architecture/retailpilot-ai-architecture.md](docs/architecture/retailpilot-ai-architecture.md)
- **Hướng dẫn sử dụng cho chủ tiệm:** [docs/user-guide/HUONG_DAN_SU_DUNG_RETAILPILOT_AI.md](docs/user-guide/HUONG_DAN_SU_DUNG_RETAILPILOT_AI.md)
- **Cloudflare Edge Worker:** [cloudflare/README.md](cloudflare/README.md)
- **Nguyên mẫu học thuật ban đầu:** `app.py` (Streamlit) & `prototype/` (lưu giữ làm tài liệu đối chiếu).
