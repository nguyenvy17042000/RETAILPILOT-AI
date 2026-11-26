# Thiết kế nâng cấp RetailPilot AI — Chuyển đổi sang mô hình KiotViet-First

**Ngày:** 24/11/2026  
**Phạm vi:** Dự án nâng cấp toàn diện (Backend API + KiotViet Read/Write Integration + Frontend UX + Onboarding + Order Export)  
**Trạng thái:** Đã qua rà soát kỹ sư độc lập (*Builder Check*) — sẵn sàng phê duyệt trước khi lập kế hoạch triển khai

---

## 1. Mục tiêu & Lý do (Intent & The Why)

Chủ cửa hàng tạp hóa và bán lẻ Việt Nam đang dùng **KiotViet** gặp rào cản lớn khi phải tự xuất 2–3 file Excel hóa đơn/tồn kho mỗi tuần rồi tải thủ công lên phần mềm khác, và sau khi nhận gợi ý nhập hàng lại phải tự gõ tay hoặc định dạng lại file để đưa ngược vào KiotViet.

Đợt nâng cấp này chuyển định vị sản phẩm **RetailPilot AI** sang mô hình **KiotViet-First khép kín 2 chiều**:
1. **Đầu vào tự động 100% từ KiotViet:** Bỏ toàn bộ giao diện tải file Excel thủ công, ghép cột và các nền tảng POS khác (Sapo/iPOS). Người dùng kết nối thẳng với gian hàng KiotViet qua Public API ngay sau khi đăng ký, chọn đích danh chi nhánh và đồng bộ tự động mỗi đêm.
2. **Đầu ra nhập hàng khớp chuẩn KiotViet theo 2 cách linh hoạt:** Ở Bước 2 Đặt đơn nhập hàng, trên từng phiếu theo Nhà cung cấp, chủ tiệm có thể:
   - **Tải file Excel đúng mẫu nhập hàng KiotViet** (`Mã hàng, Tên hàng, ĐVT, Số lượng, Đơn giá, Giảm giá`) tách riêng từng nhà cung cấp (hoặc tải 1 file `.zip` gồm tất cả nhà cung cấp), **HOẶC**
   - **Bấm 1 chạm "Đẩy Phiếu tạm lên KiotViet"** qua API (`POST /purchaseorders`, `isDraft: true`) để tạo ngay phiếu nhập tạm `PNxxxxxx` trên KiotViet và đồng bộ tức thì số lượng `Đang về: +X`.

---

## 2. Mục tiêu, Phi mục tiêu & Điều cần tránh

### Mục tiêu (Goals)
- **Trải nghiệm mới KiotViet-only mạch lạc từ phút đầu:** Đăng ký xong → đi vào màn hình hướng dẫn kết nối KiotViet 3 bước (`/app/connect`), vẫn có lối *"Xem thử dữ liệu mẫu trước"* cho người dùng chưa sẵn khóa API.
- **Tồn kho 1 nguồn sự thật (Single Source of Truth = KiotViet):** Hỗ trợ chọn đích danh 1 chi nhánh KiotViet, đồng bộ nhanh từ thanh Header, đồng bộ lại trọn 12 tháng lịch sử khi cần, và thay thao tác cộng tồn cục bộ bằng làm mới tồn từ KiotViet.
- **Minh bạch chất lượng dữ liệu KiotViet:** Hiển thị báo cáo gọn sau mỗi lần đồng bộ (số mã đủ điều kiện, số mã bị bỏ qua do thiếu giá vốn hoặc chưa có đơn, kèm danh sách để chủ tiệm bổ sung trên KiotViet).
- **Khép kín luồng nhập hàng về KiotViet:** Xuất Excel đúng chuẩn KiotViet cho từng NCC (+ gói ZIP), đẩy thẳng Phiếu tạm `PNxxxxxx` lên KiotViet an toàn (chống đẩy trùng), lưu vết mã `PNxxxxxx` trong Lịch sử đơn nhập.
- **Nhất quán thông điệp sản phẩm:** Toàn bộ câu chữ trên Landing Page, Pricing, Auth, Header và Empty States thống nhất định vị **KiotViet-only**, đồng thời sửa chi tiết hiển thị dấu `~` → `khoảng` ở dòng lãi gộp dự kiến để không bị nhìn nhầm thành số âm.

### Phi mục tiêu (Non-Goals)
- Không hỗ trợ đồng bộ gộp nhiều chi nhánh cùng lúc trong cùng một cửa hàng RetailPilot (mỗi cửa hàng RetailPilot gắn 1 chi nhánh KiotViet đã chọn).
- Không tự động bấm **Hoàn thành** phiếu nhập kho trên KiotViet (chỉ tạo **Phiếu tạm `isDraft: true`** để chủ tiệm kiểm đếm thực tế khi hàng tới rồi tự xác nhận trên KiotViet).
- Không tự động tạo Nhà cung cấp mới hoặc Hàng hóa mới trên KiotViet qua API.
- Không xóa các endpoint upload cũ ở tầng API backend hay sửa đổi lõi phân tích trong `retailpilot_ai/src/`.

### Điều tối kỵ (Anti-Goals)
- **Đẩy trùng phiếu nhập tạm:** Bấm đúp nút đẩy hoặc làm mới trang tạo ra 2 phiếu `PNxxxxxx` giống hệt nhau trên KiotViet.
- **Lẫn tồn kho đa chi nhánh:** Cửa hàng KiotViet có 2 chi nhánh nhưng tồn kho/hóa đơn bị cộng dồn chéo làm sai hoàn toàn số gợi ý nhập.
- **Rò rỉ khóa API KiotViet:** Lộ `Client Secret`, access token hoặc khóa thô ra response API, log hoặc giao diện; cho phép tài khoản nhân viên (`staff`) xem/đổi cấu hình KiotViet hoặc đẩy phiếu lên KiotViet.
- **Phá vỡ lõi tính toán & kiểm thử hiện có:** Làm thay đổi `retailpilot_ai/src/`, `retailpilot_ai/app.py`, hoặc làm gãy bộ test tự động đang xanh.

---

## 3. Ràng buộc kỹ thuật đã kiểm chứng

1. **Bất biến lõi:** Tuyệt đối không chỉnh sửa `retailpilot_ai/src/` và `retailpilot_ai/app.py`.
2. **Di trú CSDL an toàn:** Dự án không dùng Alembic mà dùng cơ chế thêm cột cộng dồn `api/db.py::_ensure_columns` tương thích cả SQLite hiện tại (`retailpilot.db`) lẫn PostgreSQL. Mọi cột mới phải có giá trị mặc định hoặc nullable.
3. **KiotViet Public API (đã kiểm chứng thực tế trên gian hàng `taphoanguyennguyen`):**
   - OAuth token: `POST https://id.kiotviet.vn/connect/token` (`client_credentials`, scope `PublicApi.Access`).
   - Đọc danh mục: `GET /branches`, `GET /suppliers`, `GET /products?includeInventory=true&isActive=true`, `GET /invoices?fromPurchaseDate=...&toPurchaseDate=...` (chia lát 31 ngày, lọc hủy `status in {2, 5}`), `GET /purchaseorders`.
   - Ghi phiếu nhập tạm: `POST /purchaseorders` với `{"branchId", "supplierId", "isDraft": true, "discount": 0, "description", "purchaseOrderDetails": [{"productId", "productCode", "productName", "quantity", "price", "discount": 0}]}` trả `200 OK` kèm `id`, `code` (`PNxxxxxx`), `status: 1`.
   - Mẫu Excel import nhập hàng của KiotViet (`Mua hàng → Nhập hàng → + Nhập hàng → Import từ file Excel`): **1 file Excel = 1 Nhà cung cấp**, 6 cột: `Mã hàng`, `Tên hàng`, `ĐVT`, `Số lượng`, `Đơn giá`, `Giảm giá`.
4. **Phân quyền (RBAC):** Chỉ chủ cửa hàng (`owner`) mới được cấu hình kết nối KiotViet, chạy đồng bộ thủ công và đẩy Phiếu tạm lên KiotViet. Nhân viên (`staff`) chỉ xem trạng thái đồng bộ và tải Excel/Zalo/PDF.

---

## 4. Các phương án kiến trúc đã cân nhắc

| Phương án | Mô tả | Đánh đổi | Quyết định |
|---|---|---|---|
| **Phương án A (Đã chọn)** | **KiotViet-First toàn diện trên nền lõi ổn định:** Chuyển 100% UI sang KiotViet-only, mở rộng additive cột trên `PosConnection` & `PurchaseOrder`, bổ sung 4 endpoint KiotViet mới, giữ nguyên lõi `src/` và lớp API upload cũ ở tầng dưới để bảo toàn bộ test. | Tầng backend vẫn còn mã nguồn upload cũ không lộ ra UI, đổi lại triển khai thống nhất 1 mạch, 0 rủi ro gãy lõi AI/tối ưu và dễ mở rộng POS khác về sau. | **Đã chọn** |
| **Phương án B** | Xóa triệt để toàn bộ mã nguồn Upload Excel & Sapo/iPOS ở cả Backend lẫn Frontend. | Mã nguồn tối giản nhất nhưng phạm vi đập phá quá rộng, phải viết lại hàng chục test đang xanh, rủi ro hồi quy cao. | Loại |
| **Phương án C** | Chia 2 đợt: Đợt 1 chỉ làm UI KiotViet-only + xuất Excel; Đợt 2 mới làm đẩy API Phiếu tạm + Chọn chi nhánh + Báo cáo chất lượng. | Phải sửa đi sửa lại `OrdersPage`, `AccountPage`, `PosConnection` 2 lần, trải nghiệm đợt 1 chưa khép kín. | Loại |

---

## 5. Thiết kế chi tiết

### 5.1. Mở rộng lược đồ CSDL (`api/models.py` & `api/db.py`)

Thêm các cột mới theo cơ chế additive qua `_ensure_columns` (tương thích SQLite & PostgreSQL):

1. **Bảng `pos_connections`:**
   - `branch_id` (`INTEGER NULL`): ID chi nhánh KiotViet đã chọn để đồng bộ & đẩy phiếu tạm.
   - `branch_name` (`VARCHAR(255) NOT NULL DEFAULT ''`): Tên chi nhánh hiển thị trên UI.
   - `branches_cache_json` (`JSON NOT NULL DEFAULT '[]'`): Danh sách chi nhánh gần nhất từ KiotViet `[{"id": 181055, "name": "Chi nhánh trung tâm", "is_active": true}]`.
   - `suppliers_cache_json` (`JSON NOT NULL DEFAULT '[]'`): Danh sách nhà cung cấp thật gần nhất từ KiotViet `[{"id": 566371, "code": "NCC0002", "name": "Công ty Hoàng Gia"}]`.
   - `last_sync_diagnostics_json` (`JSON NOT NULL DEFAULT '{}'`): Báo cáo chất lượng dữ liệu của lần đồng bộ gần nhất.

2. **Bảng `purchase_orders`:**
   - `kiotviet_po_sync_json` (`JSON NOT NULL DEFAULT '{}'`): Bản đồ theo tên nhà cung cấp (khóa là tên `supplier` trong `supplier_groups_json`) lưu vết phiếu tạm đã đẩy sang KiotViet và trạng thái đối soát:
     ```json
     {
       "Công ty Hoàng Gia": {
         "po_id": 13047099,
         "po_code": "PN000051",
         "supplier_id": 566371,
         "supplier_name": "Công ty Hoàng Gia",
         "branch_id": 181055,
         "branch_name": "Chi nhánh trung tâm",
         "item_count": 3,
         "total_vnd": 4850000,
         "status": "draft",
         "pushed_at": "2026-11-24T03:15:00Z",
         "completed_at": null,
         "previous_po_codes": []
       }
     }
     ```
     *(Trạng thái `status` nhận 1 trong 3 giá trị: `"draft"` | `"completed"` | `"cancelled"`).*

### 5.2. Backend — Kết nối KiotViet, Chế độ Demo, Chọn Chi nhánh, Đối soát `PNxxxxxx` & Báo cáo chất lượng

Cập nhật [pos_sync_service.py](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20Nền%20tảng%20hỗ%20trợ%20ra%20quyết%20định%20kinh%20doanh%20ứng%20dụng%20trí%20tuệ%20nhân%20tạo-20261119T140556Z-1-001/retailpilot_ai/api/services/pos_sync_service.py), [pos_scheduler.py](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20Nền%20tảng%20hỗ%20trợ%20ra%20quyết%20định%20kinh%20doanh%20ứng%20dụng%20trí%20tuệ%20nhân%20tạo-20261119T140556Z-1-001/retailpilot_ai/api/services/pos_scheduler.py), [pos_sync.py](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20Nền%20tảng%20hỗ%20trợ%20ra%20quyết%20định%20kinh%20doanh%20ứng%20dụng%20trí%20tuệ%20nhân%20tạo-20261119T140556Z-1-001/retailpilot_ai/api/routers/pos_sync.py):

1. **Endpoint mới #1 — `POST /api/v1/pos-sync/discover` (Owner-only):**
   - Nhận `{retailer_name, client_id?, client_secret?}` (nếu `client_id`/`client_secret` để trống sẽ dùng khóa mã hóa đã lưu của cửa hàng).
   - Xác thực OAuth với KiotViet, gọi `GET /branches`, `GET /suppliers`, `GET /products?pageSize=1`.
   - Lưu `branches_cache_json` và `suppliers_cache_json` lên `PosConnection` (nếu đã tồn tại cấu hình) và trả về `{ok, retailer_name, product_count, branches: [...], suppliers: [...], default_branch_id, message}`.

2. **Endpoint mới #2 — `POST /api/v1/pos-sync/demo` (Owner-only) *(quyết định kỹ thuật nhằm bảo toàn 100% bài test hiện có)*:**
   - Kích hoạt dữ liệu mẫu ngay khi người dùng bấm *"Xem thử với dữ liệu mẫu trước →"* ở `/app/connect`.
   - Sinh bộ dữ liệu tạp hóa mẫu 7,5 tháng sẵn có trong mã nguồn (`_generate_local_test_pos_bundle()`, không cần đóng gói thêm file ngoài vào Docker image), tạo `DatasetUpload(is_demo=True)` + `AnalysisSnapshot`, đặt `store.is_demo_mode = True` và `store.active_upload_id = upload.id`.
   - Giữ nguyên `/api/v1/datasets/activate-demo` trả `404` (không phá `test_datasets_api.py:90`) và giữ nguyên hành vi `use_test_mode=True` của `POST /api/v1/pos-sync/run` (không phá `test_commercial_saas_features.py`).
   - **Tự động dọn dữ liệu Demo khi chuyển sang KiotViet thật:** Trong `execute_store_pos_sync`, ở lần đồng bộ KiotViet thật thành công đầu tiên khi `store.is_demo_mode == True`, tự động xóa các `PurchaseOrder` gắn với `DatasetUpload.is_demo == True` và các `StoreSkuOverride` mang mã `POS-*` để `Lịch sử đơn nhập` của cửa hàng thật luôn sạch 100%.

3. **Nâng cấp `PUT /api/v1/pos-sync/config` & `GET /api/v1/pos-sync/config`:**
   - Hỗ trợ lưu và trả thêm `branch_id`, `branch_name`, `branches` (từ `branches_cache_json`), `suppliers` (từ `suppliers_cache_json`), `last_sync_diagnostics` (từ `last_sync_diagnostics_json`).
   - Khi đổi `branch_id` sang chi nhánh khác, tự động đánh dấu cần chạy **full backfill 12 tháng** ở lần đồng bộ kế tiếp (không merge dữ liệu cũ của chi nhánh trước).
   - Bổ sung trường tóm tắt `pos_sync_summary` trên `StoreOut` (trong `GET /api/v1/auth/me`): `{connected: bool, retailer_name: str, branch_name: str, last_synced_at: str | null, last_sync_status: str | null}` để Header `AppShell` hiển thị trạng thái KiotViet mà không tốn thêm lượt gọi thừa.

4. **Lọc đúng 1 Chi nhánh, Đối soát trạng thái `PNxxxxxx` & Sinh Báo cáo chất lượng (`fetch_pos_bundle` + `execute_store_pos_sync`):**
   - Khi `branch_id` được chọn:
     - Với mỗi sản phẩm từ `/products?includeInventory=true&isActive=true`, **chỉ lấy bản ghi `inventories` có `inv["branchId"] == branch_id`** (nếu sản phẩm không có bản ghi ở chi nhánh đó thì coi `onHand = 0`).
     - Với `/invoices`, truyền thêm `branchIds=branch_id` vào query string (và lọc hậu kiểm `inv.get("branchId") == branch_id` nếu trường có mặt).
     - Với `/purchaseorders`, chỉ tính `incoming_by_sku` và `supplier_by_sku` từ các phiếu có `po.get("branchId") == branch_id` (nếu có).
   - **Tự động đối soát trạng thái phiếu tạm `PNxxxxxx` đã đẩy từ RetailPilot:** Trong mỗi lượt đồng bộ KiotViet thật (nhanh hoặc định kỳ đêm), quét các đơn `PurchaseOrder` của cửa hàng đang có mục trong `kiotviet_po_sync_json` với `status == "draft"`:
     - So khớp `po_id` với danh sách phiếu vừa kéo từ `/purchaseorders`; nếu `po_id` không nằm trong các trang gần nhất thì gọi kiểm tra trực tiếp `GET /purchaseorders/{po_id}` (nếu KiotViet trả `404` coi như đã xóa/hủy).
     - KiotViet `status == 3` (*Đã nhập hàng*) → cập nhật `kiotviet_po_sync_json[sup].status = "completed"` và `completed_at`. Khi **toàn bộ** nhà cung cấp trong `order.supplier_groups_json` đều ở trạng thái `"completed"`, tự động chuyển `order.status = "received"` và ghi nhận `order.received_at`.
     - KiotViet `status == 4` (*Đã hủy*) hoặc `404` → cập nhật `kiotviet_po_sync_json[sup].status = "cancelled"` để mở khóa cho phép chủ tiệm đẩy lại phiếu mới.
   - Luôn làm mới `suppliers_cache_json` và `branches_cache_json` trong mỗi lần đồng bộ thật.
   - Ghi nhận cấu trúc `SyncDiagnostics` chi tiết:
     ```json
     {
       "sync_mode": "full_12m",
       "branch_name": "Chi nhánh trung tâm",
       "total_catalog_skus": 38,
       "synced_skus": 18,
       "skipped_missing_cost_count": 12,
       "skipped_unsold_count": 8,
       "skipped_incomplete_invoice_lines": 0,
       "cancelled_invoices_excluded": 2,
       "complete_months_count": 8,
       "ml_available": true,
       "skipped_missing_cost_skus": [
         {"sku": "SP0001", "product_name": "Bánh quy ABC", "reason": "Thiếu giá vốn trên KiotViet"}
       ],
       "skipped_unsold_skus": [
         {"sku": "SP0002", "product_name": "Nước suối XYZ", "reason": "Chưa phát sinh hóa đơn trong kỳ đồng bộ"}
       ]
     }
     ```
     *(Mỗi danh sách chi tiết giới hạn tối đa 50 dòng để nhẹ JSON và hiển thị nhanh trên UI).*

### 5.3. Backend — Đầu ra Đơn nhập hàng chuẩn KiotViet (`api/routers/orders.py` & `api/services/kiotviet_po_service.py`)

Tạo module mới `api/services/kiotviet_po_service.py` tách gọn logic xuất Excel/ZIP chuẩn KiotViet và đẩy Phiếu nhập tạm qua API:

1. **Endpoint mới #3 — Xuất Excel chuẩn nhập hàng KiotViet: `GET /api/v1/orders/{order_id}/export/kiotviet-excel`**
   - Query param tùy chọn: `supplier: str | None = None`.
   - Cấu trúc file `.xlsx` cho 1 nhà cung cấp (sheet `MauNhapHang`, đúng chuẩn màn hình `Mua hàng → Nhập hàng → + Nhập hàng → Import từ file Excel` đã xác minh thực tế trên KiotViet):
     - Cột: `Mã hàng`, `Tên hàng`, `ĐVT`, `Số lượng`, `Đơn giá`, `Giảm giá` (mặc định `0`).
     - `Đơn giá` lấy từ `purchase_unit_cost` (làm tròn số nguyên VNĐ), `Số lượng` lấy `order_qty > 0`.
   - Quy tắc trả file:
     - Nếu truyền `supplier` (hoặc đơn hàng chỉ có đúng 1 nhóm NCC): trả về **1 file `.xlsx`** (`nhap_hang_kiotviet_PO-00001_<ten-ncc>.xlsx`).
     - Nếu bỏ trống `supplier` và đơn hàng có **`>= 2` nhóm NCC**: đóng gói **1 file `.zip`** (`nhap_hang_kiotviet_PO-00001_theo_NCC.zip`), bên trong là từng file `.xlsx` riêng cho mỗi NCC.
   - Giữ nguyên endpoint cũ `GET /api/v1/orders/{order_id}/export/excel` để không vỡ bài kiểm thử cũ.

2. **Endpoint mới #4 — Đẩy thẳng Phiếu nhập tạm lên KiotViet: `POST /api/v1/orders/{order_id}/push-kiotviet` (Owner-only)**
   - Request body:
     ```json
     {
       "supplier": "Công ty Hoàng Gia",
       "kiotviet_supplier_id": 566371,
       "note": "Đơn đặt tự động từ RetailPilot AI",
       "trigger_sync_after": true
     }
     ```
   - Kiểm tra điều kiện tiên quyết:
     - Cửa hàng phải đang kết nối KiotViet thật (`PosConnection` tồn tại, `provider == "kiotviet"`, `use_test_mode == False`, có credentials). Nếu đang ở chế độ Demo → trả `400` với thông báo hướng dẫn kết nối KiotViet.
     - **Chống đẩy trùng có nhận diện phiếu hủy (Idempotency):** Nếu `order.kiotviet_po_sync_json[supplier]` tồn tại với `status in {"draft", "completed"}` → trả `409 Conflict` (`"Phiếu PN000051 cho nhà cung cấp 'Công ty Hoàng Gia' đã tồn tại trên KiotViet."`). Nếu trạng thái đã đối soát là `"cancelled"` → **cho phép đẩy lại** phiếu mới và lưu mã phiếu hủy cũ vào danh sách `previous_po_codes`.
   - Ánh xạ Nhà cung cấp & Chi nhánh:
     - `branch_id`: lấy từ `PosConnection.branch_id` (nếu chưa có thì lấy chi nhánh đầu tiên từ KiotViet `/branches`).
     - `supplier_id`: ưu tiên `kiotviet_supplier_id` trong request; nếu không truyền thì so khớp tên (không phân biệt hoa/thường và dấu) với danh sách `/suppliers` của KiotViet. Nếu không khớp (ví dụ đang là `"Nhà cung cấp chung"`) → trả `422` kèm danh sách `available_suppliers` để UI bật ngay hộp chọn NCC KiotViet.
   - Ánh xạ `productId`:
     - Gọi `GET /products?isActive=true` (phân trang) trên KiotViet để lấy `productId` chính xác theo `productCode` (`sku`). Nếu có mã không tồn tại trên KiotViet → trả `422` liệt kê rõ các mã chưa khớp để chủ tiệm xử lý trước khi đẩy.
   - Thực thi đẩy:
     - Gọi `POST /purchaseorders` với `isDraft: true`, `branchId`, `supplierId`, `discount: 0`, `description: "Tạo từ RetailPilot AI (PO-00001 · khung 7 ngày)"` (+ `note` nếu có), `purchaseOrderDetails`.
     - Nhận `id` và `code` (`PNxxxxxx`), lưu vào `order.kiotviet_po_sync_json[supplier]` (gọi `flag_modified`), commit DB.
     - Nếu `trigger_sync_after == True`: cập nhật ngay `incoming_stock` vào snapshot hiện tại (hoặc gọi đồng bộ nhanh incremental 14 ngày trong chế độ best-effort — nếu sync lỗi mạng nhẹ vẫn trả thành công phiếu `PNxxxxxx` kèm cờ `synced_incoming: false`).
   - Response: `{ok: true, order: PurchaseOrderOut, pushed: {po_id, po_code, supplier_id, supplier_name, branch_name, item_count, total_vnd, pushed_at}, synced_incoming: bool, message: "Đã tạo phiếu nhập tạm PN000051 trên KiotViet (Công ty Hoàng Gia)."}`.

### 5.4. Frontend — Kiến trúc màn hình & Trải nghiệm KiotViet-Only

#### A. Luồng Onboarding 3 bước ngay sau đăng ký (`/app/connect` — `ConnectKiotVietPage.tsx`)
- Sau khi đăng ký thành công ở `/register` (`AuthPage.tsx`), chuyển hướng tới **`/app/connect`** thay vì `/app`.
- Người dùng vẫn vào được `/app/connect` bất cứ lúc nào từ banner Demo trên `/app` hoặc nút Header khi chưa kết nối.

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ Kết nối gian hàng KiotViet của bạn           [Bước 1] ── [2] ── [3]     │
│                                                                         │
│ Bước 1: Nhập thông tin kết nối API KiotViet                             │
│  ┌─ Hướng dẫn nhanh ─────────────────────────────────────────────────┐ │
│  │ KiotViet → Thiết lập → Thiết lập cửa hàng → Kết nối API → Copy   │ │
│  │ Tên gian hàng, Client ID và Mã bảo mật dán vào bên dưới.         │ │
│  └──────────────────────────────────────────────────────────────────┘ │
│  Tên gian hàng:  [ taphoanguyennguyen                      ]            │
│  Client ID:      [ 354e7fc4-...                            ]            │
│  Mã bảo mật:     [ ••••••••••••••••••••                    ]            │
│                                                                         │
│                  [ Kiểm tra kết nối & tải chi nhánh → ]                 │
│ ─────────────────────────────────────────────────────────────────────── │
│ Chưa sẵn khóa API lúc này?   [ Xem thử với dữ liệu mẫu trước → ]        │
└─────────────────────────────────────────────────────────────────────────┘
```

- **Bước 2:** Hiện tên gian hàng đã xác thực + số sản phẩm, dropdown **Chọn Chi nhánh KiotViet** (tự chọn sẵn nếu có 1 chi nhánh), checkbox **Tự động đồng bộ hằng đêm lúc `22:00`** (mặc định bật).
- **Bước 3:** Bấm **`Lưu & đồng bộ 12 tháng dữ liệu KiotViet`** → hiển thị trạng thái *"Đang kéo lịch sử hóa đơn 12 tháng, tồn kho và nhà cung cấp từ KiotViet..."* → hoàn tất hiện tóm tắt nhanh (`18 mặt hàng hợp lệ · 8 tháng dữ liệu`) → tự chuyển vào `/app`.
- Nếu bấm **"Xem thử với dữ liệu mẫu trước →"**: đưa thẳng vào `/app` với bộ dữ liệu mẫu sẵn có, hiển thị banner gọn phía trên Hero: *"Đang xem dữ liệu mẫu — [Kết nối KiotViet của bạn (1 phút) →]"*.

#### B. Nút Đồng bộ nhanh trên thanh Header (`AppShell.tsx`)
- Desktop top bar & Mobile top bar (bên cạnh tên cửa hàng / pill dùng thử):
  - **Đã kết nối KiotViet thật:** Nút gọn `[↻ KiotViet · 09:42]` (tooltip hiện tên gian hàng + chi nhánh + giờ đồng bộ gần nhất). Chủ tiệm bấm trực tiếp → xoay icon, chạy `POST /api/v1/pos-sync/run`, tự refresh toàn bộ query của `/app`, `/app/orders`, `/app/inventory`, `/app/forecast` và báo toast gọn *"Đã cập nhật tồn kho & hóa đơn mới nhất từ KiotViet"*.
  - **Chưa kết nối (Demo mode):** Pill CTA màu xanh lá nhạt `[Kết nối KiotViet →]` dẫn tới `/app/connect`.

#### C. Tab `Kết nối KiotViet` trong Tài khoản (`AccountPage.tsx`, thay thế `Nạp dữ liệu`)
- Đổi nhãn sub-tab đầu tiên từ `Nạp dữ liệu` → **`Kết nối KiotViet`** (giữ route `?section=data` và `/app/account/data` để không vỡ link cũ).
- **Gỡ bỏ hoàn toàn khỏi UI:** khu vực kéo thả 3 file Excel, nút tải 3 file mẫu, chọn `KiotViet/Sapo/iPOS/Excel mẫu`, `ColumnMapperModal`, checkbox *"Dùng dữ liệu mô phỏng để thử kết nối"*.
- **Nội dung trang `Kết nối KiotViet`:**
  1. **Thẻ cấu hình kết nối KiotViet (luôn mở sẵn):** Tên gian hàng, Client ID (hiện mask hint nếu đã lưu), Mã bảo mật (để trống nếu giữ nguyên), Dropdown **Chi nhánh KiotViet**, lịch **Tự động đồng bộ hằng đêm** (`20:00`..`06:00`), và cụm 3 nút rõ vai trò:
     - `Lưu & kiểm tra kết nối`
     - `Đồng bộ nhanh` (incremental 14 ngày — nút chính)
     - `Đồng bộ lại lịch sử 12 tháng` (`?full_backfill=true` — nút phụ khi chủ tiệm mới import bổ sung hóa đơn quá khứ lên KiotViet)
  2. **Thẻ Báo cáo chất lượng dữ liệu KiotViet (`SyncDiagnosticsCard`):**
     - 4 chỉ số tóm tắt: *Mặt hàng đang phân tích* · *Thiếu giá vốn (đã bỏ qua)* · *Chưa có đơn bán (đã bỏ qua)* · *Hóa đơn hủy đã lọc*.
     - Khối mở rộng *"Xem danh sách mã bị bỏ qua"* phân 2 tab nhỏ (*Thiếu giá vốn* / *Chưa phát sinh bán*), mỗi dòng hiện `Mã hàng`, `Tên hàng`, và gợi ý hành động rõ ràng.
     - Riêng ở tab **Thiếu giá vốn**: hiển thị lời nhắc *"Sau khi bổ sung Giá vốn trên KiotViet, bấm nút dưới đây để kéo lại đủ 12 tháng doanh thu cho các mã mới cập nhật"* kèm nút 1 chạm **`Đồng bộ lại lịch sử 12 tháng`** (`POST /api/v1/pos-sync/run?full_backfill=true`), trong khi nút `Đồng bộ nhanh` luôn giữ tốc độ nhẹ 14 ngày.

#### D. Nâng cấp Đặt đơn nhập hàng (`OrdersPage.tsx`)
- **Bước 1:**
  - Đổi `Lãi gộp dự kiến ~{formatVnd(...)}` → `Lãi gộp dự kiến khoảng {formatVnd(...)}`.
  - Ô đổi Nhà cung cấp trên từng sản phẩm gợi ý trực tiếp danh sách **Nhà cung cấp thật của KiotViet** (lấy từ `suppliers_cache_json`).
- **Bước 2 (`SupplierSlipCard` & Thanh chốt đơn):**
  - Trên **mỗi thẻ Nhà cung cấp** có 3 hành động rõ ràng (không bị nút `Trợ lý AI` che khuất):
    1. **`Đẩy Phiếu tạm KiotViet`** *(nút chính màu xanh lá)*:
       - Nếu tên NCC chưa khớp `supplierId` nào của KiotViet (hoặc đang là *Nhà cung cấp chung*): mở ngay hộp chọn gọn **"Chọn NCC trên KiotViet"** từ danh sách NCC thật trước khi bấm xác nhận đẩy.
       - Nếu đơn chưa được chốt trong RetailPilot: tự động chốt đơn trước (`POST /api/v1/orders`) rồi mới gọi `POST /api/v1/orders/{id}/push-kiotviet`.
       - Sau khi đẩy thành công: nút chuyển thành badge xanh lá **`Đã đẩy KiotViet · PN000051`** (không cho bấm đẩy đúp).
       - Nếu cửa hàng đang ở chế độ Demo: hiển thị nút ở trạng thái gợi mở kèm tooltip *"Kết nối KiotViet để đẩy phiếu tạm trực tiếp"*.
    2. **`Excel nhập KiotViet`** *(nút viền)*: tải thẳng file `.xlsx` 6 cột chuẩn KiotViet cho riêng Nhà cung cấp đó (tự động chốt đơn trước nếu chưa chốt).
    3. **`Copy gửi Zalo`** *(giữ nguyên)*.
  - Trên **Thanh chốt đơn ở cuối Bước 2**:
    - `Chốt & lưu đơn`
    - `Tải Excel nhập KiotViet` (khi 1 NCC) hoặc `Tải ZIP Excel KiotViet ({N} NCC)` (khi `>= 2` NCC)
    - `Tải PDF phiếu nhập`

#### E. Vòng đời đơn nhập theo KiotViet (`AccountPage.tsx` → `Lịch sử đơn nhập`)
- Mỗi thẻ đơn `PO-00001` hiển thị:
  - Danh sách badge trạng thái đã đối soát theo từng NCC:
    - `Phiếu tạm · PN000051` (màu xanh ngọc / hổ phách — đang chờ kiểm nhận trên KiotViet)
    - `Đã nhập kho · PN000051` (màu xanh lá đậm — KiotViet đã bấm Hoàn thành)
    - `Đã hủy trên KiotViet · PN000051` (màu đỏ nhạt + nút **`Đẩy lại Phiếu tạm`**)
    - Hoặc nút **Đẩy lên KiotViet** cho các NCC chưa đẩy.
  - Nút **Tải Excel/ZIP nhập KiotViet** và **Tải PDF**.
  - **Với cửa hàng đang kết nối KiotViet thật:** thay nút *"Đã nhận hàng → cộng tồn cục bộ"* bằng nút **`Cập nhật tồn & trạng thái từ KiotViet`** (gọi đồng bộ nhanh + tự đối soát phiếu `PNxxxxxx`, tự chuyển đơn sang `Đã nhận hàng` khi KiotViet hoàn thành đủ phiếu). Vẫn giữ nút cộng tồn cục bộ khi đang dùng chế độ Demo.

#### F. Đồng bộ thông điệp KiotViet-Only (`LandingPage.tsx`, `PricingPage.tsx`, `AuthPage.tsx`, `NoDatasetCard.tsx`)
- Thay toàn bộ câu chữ nhắc đến *"tải file Excel hóa đơn & tồn kho"*, *"KiotViet, Sapo, iPOS, Excel"* thành định vị rõ ràng:
  - **Kết nối trực tiếp KiotViet trong 1 phút** — không cần xuất/nhập file thủ công mỗi ngày.
  - **Tự động đồng bộ hóa đơn, tồn kho & phiếu nhập mỗi đêm**.
  - **Xuất Excel đúng mẫu nhập hàng KiotViet hoặc đẩy thẳng Phiếu tạm `PNxxxxxx` lên KiotViet trong 1 chạm**.
- `NoDatasetCard.tsx` trỏ nút CTA chính về `/app/connect` (*"Kết nối KiotViet ngay"*).

---

## 6. Những phần để kỹ sư triển khai chủ động (Left to the Builder)

- Cách chia module helper nội bộ trong `kiotviet_po_service.py` (sanitize tên file tiếng Việt không dấu cho `.xlsx`/`.zip`, format độ rộng cột Excel).
- Cấu trúc component nhỏ bên trong `ConnectKiotVietPage.tsx` và `SyncDiagnosticsCard.tsx` (tuân thủ bảng màu design system hiện tại: xanh thương hiệu `#0F7B4F`, nền `#F6F7F6`, viền `#E3E7E4`, chữ `#111C16` / `#526058`, class `tnum` cho mọi con số).
- Thiết kế test unit/integration chi tiết trong `tests_api/` (mock KiotViet `/branches`, `/suppliers`, `/products`, `POST /purchaseorders`, kiểm tra idempotency `409`, kiểm tra lọc 1 chi nhánh, kiểm tra format 6 cột Excel & file ZIP) và cập nhật test Vitest tương ứng trên `web/src/`.
- Giữ lại hay dọn file `ColumnMapperModal.tsx` (không còn import vào `AccountPage.tsx`; có thể giữ nguyên file hoặc xóa nếu không có test nào import trực tiếp).
