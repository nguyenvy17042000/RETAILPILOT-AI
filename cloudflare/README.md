# RetailPilot AI — Cloudflare Edge Service Worker (`retailpilot-edge`)

Worker này chạy trên Cloudflare Workers và cung cấp cầu nối an toàn (bảo vệ bằng `EDGE_SECRET`) cho backend Python FastAPI kết nối trực tiếp tới các dịch vụ gốc của Cloudflare qua **native bindings** (không cần quản lý nhiều API token rời rạc):

- **Cloudflare R2 (`UPLOADS_BUCKET` → `retailpilot-uploads`, vùng APAC):** Lưu file Excel/CSV bán hàng, tồn kho và sao lưu đơn nhập hàng.
- **Cloudflare Workers AI (`AI` → `@cf/meta/llama-3.3-70b-instruct-fp8-fast`) + Cloudflare AI Gateway (`retailpilot-ai`):** Cung cấp endpoint tương thích OpenAI (`POST /ai/v1/chat/completions`) hỗ trợ `tool_calls`, tự động cache, ghi log và kiểm soát lưu lượng trên AI Gateway.
- **Cloudflare KV (`CACHE_KV` → `retailpilot-cache`):** Giới hạn tốc độ (rate limiting) theo cửa hàng và thống kê lượt gọi AI ở tầng edge.

## Các endpoint của Worker

Tất cả endpoint (trừ `GET /`) yêu cầu header `Authorization: Bearer <CLOUDFLARE_EDGE_SECRET>` hoặc `X-Edge-Secret: <CLOUDFLARE_EDGE_SECRET>`:

| Method & Path | Chức năng |
| --- | --- |
| `GET /health` | Kiểm tra trạng thái sống của R2, Workers AI, AI Gateway và KV |
| `POST /ai/v1/chat/completions` | Chat completions chuẩn OpenAI (có `tools` / `tool_calls`) qua Workers AI + AI Gateway |
| `GET /r2?prefix=&limit=` | Liệt kê danh sách file trong bucket `retailpilot-uploads` |
| `PUT /r2/<key>` | Tải file nhị phân (Excel/CSV/PDF) lên R2 |
| `GET /r2/<key>` | Tải file từ R2 |
| `DELETE /r2/<key>` | Xóa file trên R2 |
| `GET/PUT/DELETE /kv/<key>` | Đọc/ghi cache trên Cloudflare KV |

## Cấu hình tương ứng trong `retailpilot_ai/.env`

```env
CLOUDFLARE_EDGE_URL=https://retailpilot-edge.dailylexis-nguyen.workers.dev
CLOUDFLARE_EDGE_SECRET=<secret-duoc-dong-bo-khi-deploy>
CLOUDFLARE_AI_GATEWAY_ID=retailpilot-ai
CLOUDFLARE_R2_BUCKET=retailpilot-uploads
CLOUDFLARE_PUBLIC_HOSTNAME=retailpilot.tutorhub.id.vn

STORAGE_BACKEND=r2
LLM_BASE_URL=https://retailpilot-edge.dailylexis-nguyen.workers.dev/ai/v1
LLM_MODEL=@cf/meta/llama-3.3-70b-instruct-fp8-fast
LLM_API_KEY=<cung-gia-tri-voi-CLOUDFLARE_EDGE_SECRET>
```
