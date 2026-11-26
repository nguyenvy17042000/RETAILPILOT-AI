# Hướng dẫn Deploy RetailPilot AI lên AWS EC2 (Docker Compose + PostgreSQL 16 + Caddy HTTPS)

Tài liệu này hướng dẫn từng bước triển khai **RetailPilot AI** lên một máy chủ **AWS EC2 Ubuntu 24.04 LTS** với kiến trúc production trọn gói trong [`docker-compose.prod.yml`](../docker-compose.prod.yml):
- `db`: PostgreSQL 16 (`pg_data` persistent volume)
- `app`: FastAPI + Uvicorn (2 workers) + giao diện React SPA `web/dist` + PostgreSQL Rate Limiter (`RATE_LIMIT_BACKEND=db`)
- `scheduler`: Tiến trình chạy nền đồng bộ KiotViet ban đêm, retry email, dọn thông báo >90 ngày & bucket rate limit hết hạn (có PostgreSQL advisory lock)
- `caddy`: Reverse proxy & tự động cấp/gia hạn chứng chỉ HTTPS Let's Encrypt qua [`deploy/Caddyfile`](./Caddyfile)
- `backup`: Sao lưu PostgreSQL hằng ngày qua [`deploy/backup_postgres.sh`](./backup_postgres.sh)

---

## 1. Cấu hình máy chủ AWS EC2 đề xuất

- **Region:** `ap-southeast-1` (Singapore — gần Việt Nam và cùng region với Cloudflare/Neon).
- **OS Image (AMI):** **Ubuntu Server 24.04 LTS (64-bit x86)**.
- **Instance type:**
  - Tối thiểu: `t3.small` (2 vCPU, 2 GB RAM — script [`deploy/ec2_bootstrap.sh`](./ec2_bootstrap.sh) tự tạo thêm **2 GB Swap** để build `npm run build` trong Docker không bị tràn RAM).
  - Khuyến nghị nếu phục vụ nhiều cửa hàng đồng thời: `t3.medium` (2 vCPU, 4 GB RAM).
- **Ổ cứng (EBS):** **30 GB `gp3`**.
- **Elastic IP:** Gắn **1 Elastic IP cố định** cho EC2 để IP không đổi khi khởi động lại máy chủ.
- **Security Group (Inbound rules):**
  - `SSH (22/tcp)`: Chỉ mở cho **My IP** (IP máy cá nhân của bạn)
  - `HTTP (80/tcp)`: `0.0.0.0/0` *(bắt buộc mở để Caddy xác thực Let's Encrypt HTTP-01)*
  - `HTTPS (443/tcp)`: `0.0.0.0/0`

---

## 2. Tạo máy chủ EC2 (chọn Cách A hoặc Cách B)

### Cách A — Tạo nhanh qua AWS Console (khoảng 5 phút)
1. Mở **AWS Console → EC2 → Launch instance** (chọn Region `ap-southeast-1`).
2. Đặt tên `retailpilot-prod`, chọn **Ubuntu Server 24.04 LTS**, type `t3.small` (hoặc `t3.medium`), ổ cứng `30 GiB gp3`.
3. Tạo mới **Key pair (`.pem`)**, tải về lưu an toàn (ví dụ `C:\Users\<Ten>\Downloads\retailpilot-sg.pem`).
4. Ở mục **Network settings**, bật Allow HTTP (`80`), Allow HTTPS (`443`), và SSH (`22`) chọn **My IP**.
5. Mở **Advanced details → User data**, dán toàn bộ nội dung file [`deploy/ec2_bootstrap.sh`](./ec2_bootstrap.sh) để EC2 tự cài Docker, Compose, 2GB Swap và UFW ngay khi khởi tạo (nếu bỏ qua bước này, script `deploy_to_ec2.ps1` vẫn tự động chạy bootstrap khi deploy).
6. Bấm **Launch instance**, sau đó vào **Network & Security → Elastic IPs → Allocate → Associate** gắn Elastic IP vào instance vừa tạo.

### Cách B — Tạo bằng AWS CLI từ Windows (nếu bạn muốn tự động hoàn toàn)
1. Cài AWS CLI v2 và đăng nhập tài khoản AWS trên Windows:
   ```powershell
   winget install Amazon.AWSCLI
   # Mở lại PowerShell rồi cấu hình Access Key + Secret Key + Region ap-southeast-1:
   aws configure
   ```
2. Chạy tuần tự để tạo KeyPair, Security Group, EC2 Ubuntu 24.04 và Elastic IP:
   ```powershell
   $REGION = "ap-southeast-1"
   $MY_IP  = (Invoke-RestMethod "https://checkip.amazonaws.com").Trim() + "/32"

   # 1) Tạo KeyPair và lưu file .pem
   aws ec2 create-key-pair --region $REGION --key-name retailpilot-sg --query "KeyMaterial" --output text | Out-File -Encoding ascii "$env:USERPROFILE\Downloads\retailpilot-sg.pem"

   # 2) Tạo Security Group mở 22 (My IP), 80, 443
   $SG_ID = aws ec2 create-security-group --region $REGION --group-name retailpilot-sg --description "RetailPilot AI Production" --query "GroupId" --output text
   aws ec2 authorize-security-group-ingress --region $REGION --group-id $SG_ID --protocol tcp --port 22  --cidr $MY_IP
   aws ec2 authorize-security-group-ingress --region $REGION --group-id $SG_ID --protocol tcp --port 80  --cidr 0.0.0.0/0
   aws ec2 authorize-security-group-ingress --region $REGION --group-id $SG_ID --protocol tcp --port 443 --cidr 0.0.0.0/0

   # 3) Lấy AMI Ubuntu 24.04 LTS mới nhất tại Singapore & khởi tạo EC2 t3.small (30GB gp3)
   $AMI_ID = aws ssm get-parameter --region $REGION --name "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id" --query "Parameter.Value" --output text
   $INST_ID = aws ec2 run-instances --region $REGION --image-id $AMI_ID --instance-type t3.small --key-name retailpilot-sg --security-group-ids $SG_ID --block-device-mappings "DeviceName=/dev/sda1,Ebs={VolumeSize=30,VolumeType=gp3}" --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=retailpilot-prod}]" --query "Instances[0].InstanceId" --output text

   aws ec2 wait instance-running --region $REGION --instance-ids $INST_ID

   # 4) Cấp Elastic IP và gắn vào EC2
   $ALLOC_ID = aws ec2 allocate-address --region $REGION --domain vpc --query "AllocationId" --output text
   aws ec2 associate-address --region $REGION --instance-id $INST_ID --allocation-id $ALLOC_ID
   aws ec2 describe-addresses --region $REGION --allocation-ids $ALLOC_ID --query "Addresses[0].PublicIp" --output text
   ```

---

## 3. Trỏ tên miền Cloudflare sang EC2 (Bắt buộc trước khi Caddy cấp SSL)

1. Vào **Cloudflare Dashboard → DNS → Records** của tên miền `tutorhub.id.vn`.
2. Đổi bản ghi `retailpilot` (trước đây trỏ Tunnel `cfargotunnel.com`) thành bản ghi **`A`** trỏ về **Elastic IP của EC2**.
3. **Quan trọng ở lần cấp SSL đầu tiên:** Chuyển nút Proxy thành **DNS only (đám mây xám)** trong vài phút để Caddy kết nối trực tiếp cổng 80/443 lấy chứng chỉ Let's Encrypt sạch sẽ.
4. Sau khi vào `https://retailpilot.tutorhub.id.vn` thấy khóa xanh thành công, bạn có thể bật lại **Proxied (đám mây cam)** kèm **SSL/TLS mode = Full (strict)**.
5. Sau khi chuyển xong, tắt dịch vụ tunnel cũ trên máy Windows bằng PowerShell (Admin) để tránh chạy song song ngoài ý muốn:
   ```powershell
   Stop-Service Cloudflared
   Set-Service Cloudflared -StartupType Manual
   ```

---

## 4. Chuẩn bị file `.env` Production trên EC2

Trước khi khởi chạy Docker Compose, cần tạo `/opt/retailpilot/.env` (dựa theo [`.env.example`](../.env.example)):

```bash
# Trên EC2 (hoặc tạo file .env.prod ở máy local rồi truyền -EnvFile vào script deploy)
cp /opt/retailpilot/.env.example /opt/retailpilot/.env
nano /opt/retailpilot/.env
chmod 600 /opt/retailpilot/.env
```

Các biến bắt buộc phải điền chuẩn:
- **Domain & Security:**
  - `APP_ENV=production`
  - `APP_DOMAIN=retailpilot.tutorhub.id.vn`
  - `APP_PUBLIC_URL=https://retailpilot.tutorhub.id.vn`
  - `COOKIE_SECURE=true`
  - `EXPOSE_DEV_RESET_CODE=false`
  - `RATE_LIMIT_BACKEND=db`
  - `JWT_SECRET=<chuỗi ngẫu nhiên >= 32 ký tự>` *(tránh dùng mặc định)*
  - `CREDENTIAL_ENCRYPTION_KEY=<chuỗi ngẫu nhiên >= 32 ký tự>`
    > **QUAN TRỌNG nếu chuyển dữ liệu từ `retailpilot.db` cũ:** Bắt buộc **giữ nguyên đúng `CREDENTIAL_ENCRYPTION_KEY`** đang dùng ở `.env` máy local! Nếu đổi khóa này mà không xoay khóa trước, toàn bộ credential KiotViet đang mã hóa của 4 cửa hàng sẽ không giải mã được.
  - `ADMIN_API_KEY=...`, `ADMIN_EMAIL=...`, `ADMIN_PASSWORD=...`
- **PostgreSQL 16 (dùng cho cả container `db`, `app`, `scheduler`, `backup`):**
  - `POSTGRES_DB=retailpilot`
  - `POSTGRES_USER=retailpilot`
  - `POSTGRES_PASSWORD=<mật khẩu mạnh — KHÔNG chứa ký tự đặc biệt dễ vỡ URL như @:/#? và KHÔNG dùng change_me_strong_password>`
  - *(Không cần đặt `DATABASE_URL` nếu dùng container `db` trong Compose, vì `docker-compose.prod.yml` tự ghép `postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}`.)*
- **Email (Resend), Cloudflare Edge Worker / R2, LLM, VietQR:**
  - Chép lại từ `.env` hiện tại: `EMAIL_PROVIDER=resend`, `EMAIL_FROM`, `RESEND_API_KEY`, `STORAGE_BACKEND=r2`, `S3_BUCKET`, `CLOUDFLARE_EDGE_URL`, `CLOUDFLARE_EDGE_SECRET`, `LLM_MODEL`, `LLM_API_KEY`, `VIETQR_BANK_NAME`, `VIETQR_ACCOUNT_NO`, `VIETQR_ACCOUNT_NAME`, `PAYMENT_WEBHOOK_SECRET` (nếu dùng SePay/PayOS tự động).
- **Thông tin hỗ trợ & pháp nhân công khai (tùy chọn Phase 05):**
  - `SUPPORT_EMAIL=hotro@retailpilot.vn`
  - `SUPPORT_HOURS="Thứ 2 – Thứ 7 (8:00 – 18:00)"`
  - Điền thêm `SUPPORT_HOTLINE`, `SUPPORT_ZALO_URL`, `COMPANY_LEGAL_NAME`, `COMPANY_TAX_CODE`, `COMPANY_ADDRESS` nếu muốn hiển thị trên footer, `/help`, `/terms`, `/privacy`.

---

## 5. Chạy deploy từ Windows PowerShell

Từ thư mục `retailpilot_ai` trên Windows:

```powershell
# Trường hợp 1: Đã tạo sẵn /opt/retailpilot/.env trên EC2 (hoặc deploy cập nhật code mới)
.\deploy\deploy_to_ec2.ps1 `
  -Ec2Host <ELASTIC_IP_EC2> `
  -KeyPath "$env:USERPROFILE\Downloads\retailpilot-sg.pem"

# Trường hợp 2: Đẩy kèm file .env chuẩn bị sẵn ở local + snapshot retailpilot.db để migrate lên PostgreSQL
.\deploy\deploy_to_ec2.ps1 `
  -Ec2Host <ELASTIC_IP_EC2> `
  -KeyPath "$env:USERPROFILE\Downloads\retailpilot-sg.pem" `
  -EnvFile ".\.env.prod" `
  -UploadSqliteForMigration
```

---

## 6. Chuyển dữ liệu từ `retailpilot.db` cũ sang PostgreSQL 16 (nếu cần giữ 10 users / 9 stores)

Nếu ở bước 5 bạn có gắn `-UploadSqliteForMigration` (đã đẩy `migration_source.db` lên `/opt/retailpilot`), SSH vào EC2 và chạy các lệnh sau:

```bash
cd /opt/retailpilot
docker compose -f docker-compose.prod.yml cp migration_source.db app:/tmp/migration_source.db
docker compose -f docker-compose.prod.yml exec -u 0 app chown appuser:appuser /tmp/migration_source.db
docker compose -f docker-compose.prod.yml exec app python scripts/migrate_sqlite_to_postgres.py --sqlite-path /tmp/migration_source.db --force-truncate
docker compose -f docker-compose.prod.yml exec app rm -f /tmp/migration_source.db
docker compose -f docker-compose.prod.yml restart app scheduler
rm -f /opt/retailpilot/migration_source.db
```

---

## 7. Checklist kiểm tra sau khi deploy

1. Kiểm tra container đang khỏe trên EC2:
   ```bash
   cd /opt/retailpilot
   docker compose -f docker-compose.prod.yml ps
   docker compose -f docker-compose.prod.yml logs --tail=50 app scheduler caddy
   ```
2. Mở trình duyệt kiểm tra trực tiếp trên domain thật:
   - `https://retailpilot.tutorhub.id.vn/api/v1/health` → trả `{"status":"ok"}`
   - `https://retailpilot.tutorhub.id.vn/` → Landing Page & nút vào `/help`, `/terms`, `/privacy`, `/refund-policy`
   - `https://retailpilot.tutorhub.id.vn/app` → Đăng nhập, kiểm tra Checklist Onboarding, Chuông thông báo, Chế độ dữ liệu mẫu / KiotViet
   - `https://retailpilot.tutorhub.id.vn/admin` → Bảng điều khiển Admin 4 tab & `System Health`
3. Kiểm tra sao lưu PostgreSQL chạy thử được ngay:
   ```bash
   docker compose -f docker-compose.prod.yml exec backup /bin/sh /usr/local/bin/backup_postgres.sh
   ```
