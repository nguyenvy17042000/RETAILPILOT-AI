# Thiết kế nâng cấp Trợ lý AI RetailPilot (Copilot v3 — Agentic Business Copilot)

**Ngày:** 24/11/2026  
**Phạm vi:** Dự án nâng cấp toàn diện Trợ lý AI (Backend Agentic Loop + Tool Registry + Human-in-the-Loop Actions + True SSE Streaming + Cloudflare Worker + Frontend Dual Surface Drawer & `/app/copilot`)  
**Trạng thái:** Đã qua rà soát kỹ sư độc lập (*Builder Check*) & chốt toàn bộ điểm mở — sẵn sàng phê duyệt trước khi lập kế hoạch triển khai

---

## 1. Mục tiêu & Lý do (Intent & The Why)

Chatbot hiện tại của **RetailPilot AI** (Copilot v2) được xây theo mô hình định tuyến bằng 8 luật regex cứng (`_classify_v2_intent` trong `api/services/copilot_service.py`), tắt AI đám mây mặc định (`ai_cloud_enabled=False`), che toàn bộ số tiền mặc định (`ai_mask_cost=True`), giả lập tiến trình bằng `setTimeout`, và chỉ có 6 tool đọc đơn giản. Hệ quả là khi chủ tiệm hỏi tự nhiên hơi lệch khỏi vài câu mẫu (so sánh nhiều mặt hàng, lọc theo biên lãi, hỏi kịch bản giá tăng/giảm, hỏi tư vấn bán lẻ, hỏi cách dùng KiotViet/RetailPilot, hoặc yêu cầu chỉnh phương án nhập), chatbot rơi vào văn mẫu `summary` chung chung và tạo cảm giác "hỏi – đáp đơn sơ, không hiểu ý".

Tham chiếu kiến trúc của các sản phẩm AI hàng đầu hiện nay (**Shopify Sidekick**, **ChatGPT**, **Perplexity**, **Intercom Fin**, **Notion AI**, **ThoughtSpot**), đợt nâng cấp này biến chatbot của RetailPilot AI thành một **Trợ lý kinh doanh bán lẻ Agentic thực thụ**:
1. **Hiểu tự do & suy luận nhiều bước (LLM-first):** Bỏ định tuyến regex cứng; LLM đọc trọn ngữ cảnh cửa hàng, lịch sử hội thoại, quy tắc ghi nhớ của chủ tiệm và tự phối hợp nhiều công cụ dữ liệu/tối ưu toán học. Khi câu hỏi mơ hồ, AI chủ động hỏi làm rõ kèm nút chọn nhanh thay vì đoán sai.
2. **Làm được hành động thật có xác nhận (Human-in-the-Loop kiểu Shopify Sidekick):** Ngoài giải đáp, AI chuẩn bị sẵn thẻ xem trước hành động (tùy chỉnh bản nháp đơn nhập, chốt lưu đơn nhập PO trên RetailPilot, cập nhật thông số SKU/NCC/MOQ, kích hoạt đồng bộ KiotViet, lưu quy tắc cửa hàng, soạn tin nhắn Zalo, mở/lọc màn hình) để chủ tiệm xác nhận 1 chạm.
3. **Trải nghiệm trò chuyện "sống" chuẩn ChatGPT/Perplexity:** Streaming thật qua SSE (hiển thị đúng tool đang chạy thật + chạy chữ trực tiếp + thẻ tương tác/biểu đồ/bảng sinh từ kết quả tool), quản lý nhiều phiên hội thoại, bộ nhớ cửa hàng, gợi ý `@sản phẩm`, và hoạt động liền mạch trên **2 không gian** (Drawer trượt bên phải + trang toàn màn hình `/app/copilot`).

---

## 2. Mục tiêu, Phi mục tiêu & Điều tối kỵ

### Mục tiêu (Goals)
- **Não Agentic linh hoạt, không bịa số liệu:** Chuyển sang vòng lặp LLM-first (tối đa 5 vòng gọi tool) kết hợp chặt với dữ liệu thật của cửa hàng và bộ giải `OR-Tools MIP`. Số liệu định lượng (tồn kho, dự báo, giá vốn, lãi gộp, phương án chia vốn) luôn do Python/OR-Tools tính chính xác; LLM đóng vai trò hiểu ý, chọn công cụ, giải thích và tư vấn.
- **Trợ lý kinh doanh bán lẻ toàn diện:** Hỗ trợ tự nhiên cả 4 nhóm nhu cầu: (a) phân tích & mô phỏng số liệu cửa hàng, (b) tư vấn kinh doanh bán lẻ (xả hàng tồn, làm combo, quản lý dòng tiền, mùa vụ), (c) hướng dẫn sử dụng RetailPilot AI & kết nối KiotViet, và (d) giao tiếp tự nhiên (chào hỏi, làm rõ yêu cầu).
- **Thiết lập mặc định thông minh, giữ trọn quyền kiểm soát bảo mật:** Cửa hàng mới mặc định bật `ai_cloud_enabled=True` và `ai_mask_cost=False` cho tài khoản Chủ cửa hàng để AI đọc đủ số liệu tài chính ngay từ câu hỏi đầu tiên; vẫn giữ công tắc *"Che giá vốn khi gửi AI"* trong Cài đặt cho ai cần riêng tư tối đa, và giữ khóa RBAC tuyệt đối với tài khoản Nhân viên (`staff`).
- **Hành động có xác nhận an toàn & chống thực thi trùng (Idempotent HITL):** Mọi thay đổi dữ liệu đều đi qua bản ghi `CopilotActionProposal` ở trạng thái `pending` kèm thẻ xem trước chi tiết (diff/bảng mặt hàng), chỉ thực thi khi chủ tiệm bấm nút **Xác nhận**, tự hết hạn sau 30 phút đối với thao tác nhạy cảm về tồn kho (chốt PO, đồng bộ KiotViet), và chống bấm đúp.
- **Streaming SSE thật & Dual Surface UI:** Thay hoàn toàn hiệu ứng `setTimeout` giả bằng SSE thật (`POST /api/v1/copilot/ask/stream`) + hỗ trợ `stream: true` trên `cloudflare/worker.js`; chia sẻ cùng một lõi hội thoại giữa Drawer bên phải và trang toàn màn hình `/app/copilot` (có thanh lịch sử phiên chat tìm/đổi tên/ghim/xóa và mục quản lý Quy tắc cửa hàng).
- **Bảo toàn chế độ fallback & tương thích ngược:** Giữ hoạt động ổn định của `POST /api/v1/copilot/ask` (non-streaming) và chế độ phân tích nội bộ khi cửa hàng tắt AI đám mây hoặc server không có `LLM_API_KEY`/mất kết nối AI.

### Phi mục tiêu (Non-Goals)
- **Không tự đẩy phiếu nhập sang KiotViet từ khung chat:** Chốt đơn (PO) qua chatbot chỉ lưu đơn nhập trên RetailPilot (`PurchaseOrder`); thao tác đẩy phiếu tạm `PNxxxxxx` lên KiotViet vẫn thực hiện thủ công tại mục Lịch sử đơn nhập để chủ tiệm kiểm soát rủi ro bên POS.
- **Không dùng Text-to-SQL tự do** và **không cài framework agent nặng** (LangChain/LangGraph).
- **Không sửa lõi thuật toán dự báo/tối ưu** trong `retailpilot_ai/src/` và `retailpilot_ai/app.py`.
- **Không triển khai nhập giọng nói (Voice) hay đính kèm ảnh/tệp tin** trong đợt này (tập trung văn bản, `@mention`, thẻ tương tác và hành động).
- **Không tổng hợp dữ liệu đa chi nhánh** (giữ nguyên mô hình 1 cửa hàng = 1 chi nhánh KiotViet).

### Điều tối kỵ (Anti-Goals)
- **Bịa số liệu hoặc để LLM tự nhân chia tiền đơn nhập:** Khi đề xuất chốt đơn (`propose_confirm_purchase_order`) hoặc sửa SKU, backend Python bắt buộc đối chiếu lại SKU trong danh mục cửa hàng và tự tính đơn giá, thành tiền, tổng ngân sách — không bao giờ tin số tiền do LLM tự viết ra.
- **Tự ý ghi/xóa DB không qua nút Xác nhận hoặc thực thi trùng 2 lần:** Bấm đúp nút Xác nhận tuyệt đối không được tạo 2 đơn `PO-xxxxx` hoặc chạy 2 tiến trình đồng bộ chồng nhau.
- **Lộ dữ liệu chéo cửa hàng (Cross-tenant) hoặc vượt quyền Nhân viên (Staff RBAC):** Nhân viên không được xem giá vốn, biên lãi, doanh thu, lịch sử PO, Quy tắc cửa hàng nhạy cảm, và không được gọi/xác nhận các hành động dành riêng cho Chủ cửa hàng.
- **Loading giả bằng `setTimeout`:** Giao diện chỉ hiển thị bước tool khi nhận đúng sự kiện `tool_start` / `tool_done` từ server.
- **Đổ vỡ khi chưa deploy lại Cloudflare Worker:** Nếu `worker.js` chưa kịp deploy bản streaming (trả JSON thay vì SSE), backend Python vẫn phải tự động xử lý và stream bước tool + câu trả lời mượt về trình duyệt.

---

## 3. Ràng buộc kỹ thuật đã kiểm chứng

1. **Bất biến lõi:** Không chỉnh sửa `retailpilot_ai/src/` và `retailpilot_ai/app.py`. Toàn bộ thay đổi nằm trong `retailpilot_ai/api/`, `retailpilot_ai/web/`, `retailpilot_ai/cloudflare/worker.js`, và các bộ test tương ứng.
2. **Di trú CSDL an toàn:** Hệ thống dùng `api/db.py::init_db` (`Base.metadata.create_all` + `_ensure_columns`), không dùng Alembic, phải tương thích cả SQLite (`retailpilot.db`) và PostgreSQL. Mọi cột mới trên bảng cũ phải nullable hoặc có `DEFAULT`.
3. **Cấu trúc dữ liệu hiện tại:** Dữ liệu phân tích/dự báo/tồn kho đã tổng hợp nằm trong `AnalysisSnapshot` JSON và được `scale_horizon_items` chuyển thành `(items, meta)` trong bộ nhớ theo từng `store_id` và `horizon_days`. Do đó, các tool lọc/xếp hạng/so sánh viết bằng Python trực tiếp trên `meta` + `snapshot_dict` + ORM `PurchaseOrder`/`PosConnection` nhanh, an toàn và chính xác hơn SQL thô.
4. **Hạ tầng LLM hiện có:** `.env` đang kết nối tới Cloudflare Edge Worker (`retailpilot-edge`, model `@cf/meta/llama-3.3-70b-instruct-fp8-fast`) qua giao thức OpenAI-compatible (`/ai/v1/chat/completions`), hỗ trợ cả `tools` và `stream: true`. Hệ thống vẫn phải tương thích với OpenAI/OpenRouter/Local OpenAI-compatible và Google Gemini Native REST API qua biến môi trường `.env`.
5. **Hạn mức & giới hạn tốc độ:** Giữ nguyên giới hạn tốc độ theo phút (`copilot_rate_limit_per_min`) và hạn mức theo tháng/kỳ dùng thử (`100` lượt trial, `1.000` lượt trả phí) áp dụng cho mỗi lượt hỏi hợp lệ (`/ask` và `/ask/stream`). Các API phụ trợ (xác nhận/hủy hành động, quản lý phiên chat, quản lý Ghi nhớ cửa hàng, gửi feedback 👍/👎, tìm `@mention`) **không trừ hạn mức lượt hỏi**.
6. **Hệ thống thiết kế giao diện:** Tuân thủ hệ màu hiện có của RetailPilot AI (Xanh ngọc `#0F7B4F`, nền ấm `#FAFBF9`/`#F6F7F6`, viền `#E3E7E4`, chữ `#111C16`/`#526058`, tabular-nums `.tnum`, tiếng Việt đời thường cho chủ tiệm).

---

## 4. Các phương án kiến trúc đã cân nhắc

| Phương án | Mô tả | Đánh đổi | Quyết định |
|---|---|---|---|
| **Phương án A (Đã chọn)** | **Native Agentic Loop trong FastAPI + 16+ Tool chuẩn hóa + SSE Streaming + Hybrid Generative UI:** Viết bộ điều phối vòng lặp agent gọn nhẹ bằng Python thuần trong `api/services/copilot_agent.py`, dùng chung lõi cho cả `/ask/stream` và `/ask`, kết hợp `CopilotActionProposal` lưu DB cho HITL và nâng cấp `cloudflare/worker.js` hỗ trợ `stream: true`. | *Ưu:* Không kéo dependency nặng; kiểm soát 100% bảo mật 5 lớp, RBAC, che giá vốn và fallback nội bộ; khớp hoàn toàn với `AnalysisSnapshot` + `OR-Tools` + Cloudflare Worker. *Nhược:* Tự duy trì state machine vòng lặp agent (~350–400 dòng Python); cần deploy lại `worker.js` 1 lần để có token streaming thật từ Workers AI. | **Đã chọn** |
| **Phương án B** | **Dùng Framework Agent (`LangGraph` hoặc `PydanticAI`) + FastAPI SSE:** Dùng đồ thị agent sẵn có của thư viện ngoài để quản lý vòng lặp và interrupt/resume. | *Ưu:* Có sẵn pattern đồ thị nếu sau này xây multi-agent phức tạp. *Nhược:* Thêm dependency nặng vào `requirements.txt`/Docker; vẫn phải viết adapter riêng cho Cloudflare Edge Worker và lớp ẩn giá vốn/RBAC; tăng độ phức tạp khi debug/nâng cấp. | Loại |
| **Phương án C** | **Agentic Tool Calling + Text-to-SQL Sandbox:** Cho LLM tự sinh truy vấn SQL chỉ đọc bị khóa theo `store_id`. | *Ưu:* Trả lời truy vấn thống kê ngẫu hứng nếu dữ liệu nằm trên nhiều bảng quan hệ chuẩn. *Nhược:* Dữ liệu phân tích RetailPilot chủ yếu nằm trong `AnalysisSnapshot` JSON chứ không tách bảng từng hóa đơn, nên Text-to-SQL vừa tăng rủi ro bảo mật vừa kém hiệu quả hơn bộ tool Python lọc/so sánh linh hoạt. | Loại |

---

## 5. Thiết kế chi tiết

### 5.1. Mở rộng lược đồ CSDL (`api/models.py` & `api/db.py`)

1. **Thay đổi mặc định cho cửa hàng mới (`api/models.py` & `api/routers/auth.py`):**
   - `Store.ai_cloud_enabled`: mặc định `True` cho cửa hàng đăng ký mới (thay vì `False`).
   - `Store.ai_mask_cost`: mặc định `False` cho cửa hàng đăng ký mới (thay vì `True`).
   - *Quyết định bảo toàn cửa hàng cũ (quyết định thiết kế):* Không ép ghi đè dòng dữ liệu của cửa hàng cũ trong DB nếu họ đã lưu thiết lập; thay vào đó, khi mở Copilot mà cửa hàng đang ở `ai_cloud_enabled=False`, `ContextBar` hiển thị nút **"Bật Trợ lý AI đầy đủ"** mở popover xác nhận ngắn nêu rõ *"Bật AI đám mây và cho phép AI đọc số liệu tài chính để phân tích chính xác (có thể bật lại 'Che giá vốn' bất cứ lúc nào trong Tài khoản)"*, và chỉ gửi `PATCH /api/v1/store` `{ai_cloud_enabled: true, ai_mask_cost: false}` khi Chủ cửa hàng bấm đồng ý rõ ràng (không tự thay đổi ngầm).
   - **Cô lập phiên chat theo từng tài khoản (`user_id` + `store_id`) *(quyết định bảo mật)*:** Toàn bộ `ChatSession` và `ChatMessage` đều lọc chặt theo cả `store_id == store.id` **và** `user_id == user.id` trên mọi endpoint (`/sessions`, `/sessions/{id}/messages`, `PATCH/DELETE /sessions/{id}`, `/messages/{id}/feedback`, `/ask`, `/ask/stream`). Nhân viên (`staff`) không bao giờ nhìn thấy hay sửa/xóa lịch sử hội thoại chứa số liệu tài chính hoặc thẻ hành động của Chủ cửa hàng.
   - Cập nhật tương ứng các bài test kiểm tra giá trị mặc định khi đăng ký trong `tests_api/test_auth_and_tenancy.py`, đồng thời giữ nguyên đầy đủ các test kiểm thử hành vi khi chủ động tắt `ai_cloud_enabled=False` hoặc bật `ai_mask_cost=True`.

2. **Bổ sung cột additive trên bảng hiện có (qua `_ensure_columns` trong `api/db.py`):**
   - Bảng `chat_sessions`:
     - `summary_text` (`TEXT NULL`): bản tóm tắt ngắn các lượt hội thoại cũ khi phiên vượt quá 12 tin nhắn.
     - `is_pinned` (`BOOLEAN NOT NULL DEFAULT FALSE/0`): ghim cuộc trò chuyện quan trọng lên đầu danh sách.
   - Bảng `chat_messages`:
     - `feedback` (`VARCHAR(16) NULL`): `"up"` | `"down"` | `NULL`.
     - `feedback_note` (`TEXT NULL`): góp ý ngắn tùy chọn khi người dùng chọn 👎.
     - `cards_json` (`JSON NOT NULL DEFAULT '[]'`): danh sách nhiều thẻ cấu trúc (rich cards, action proposals, clarification, zalo draft) trong cùng 1 lượt trả lời. Giữ nguyên `action_json._rich` cho khả năng đọc lại lịch sử phiên cũ.

3. **Bảng mới `store_memories` (`StoreMemory`):**
   - Lưu quy tắc vận hành và thói quen riêng của cửa hàng (kiểu Shopify Sidekick Skills / ChatGPT Memory):
     - `id` (`INTEGER PK`), `store_id` (`FK stores.id CASCADE`, index), `user_id` (`FK users.id SET NULL`, nullable).
     - `category` (`VARCHAR(32)`): `"purchasing_rule"` | `"supplier_pref"` | `"budget_pref"` | `"store_note"`.
     - `content` (`TEXT NOT NULL`, tối đa 500 ký tự).
     - `source` (`VARCHAR(16) DEFAULT 'user'`): `"user"` | `"copilot"`.
     - `is_active` (`BOOLEAN NOT NULL DEFAULT TRUE`).
     - `created_at`, `updated_at` (`TZDateTime`).
   - Giới hạn an toàn: tối đa 30 quy tắc đang bật/cửa hàng; khi đưa vào system prompt chỉ chèn tối đa 20 quy tắc gần nhất (tổng ≤ 1.500 ký tự) được bọc trong thẻ `<store_preferences>` và lọc ký tự điều khiển chống prompt injection.
   - Phân quyền: Chỉ **Chủ cửa hàng (`owner`)** được xem, thêm, sửa, xóa `StoreMemory` và chỉ đưa vào prompt của Chủ cửa hàng (không đưa quy tắc ngân sách vào ngữ cảnh của Nhân viên).

4. **Bảng mới `copilot_action_proposals` (`CopilotActionProposal`):**
   - Quản lý vòng đời hành động Human-in-the-Loop an toàn và chống thực thi trùng:
     - `id` (`INTEGER PK`), `proposal_uid` (`VARCHAR(64) UNIQUE INDEX`, UUID4 hex).
     - `store_id` (`FK stores.id CASCADE`, index), `user_id` (`FK users.id CASCADE`, index).
     - `session_id` (`FK chat_sessions.id CASCADE`, nullable), `message_id` (`FK chat_messages.id SET NULL`, nullable).
     - `action_type` (`VARCHAR(64)`): `"apply_order_draft"` | `"confirm_purchase_order"` | `"update_sku_overrides"` | `"trigger_pos_sync"` | `"save_store_memory"` | `"delete_store_memory"`.
     - `title` (`VARCHAR(255)`), `summary` (`TEXT`).
     - `payload_json` (`JSON`): tham số đã được backend kiểm duyệt và chuẩn hóa (giá/tổng tiền luôn tính từ Python, không lấy từ LLM). Với `"confirm_purchase_order"`, bắt buộc lưu kèm **dấu vân tay dữ liệu (`fingerprint`)** gồm `active_upload_id` và bản đồ `sku -> {purchase_unit_cost, supplier}` tại thời điểm tạo bản xem trước.
     - `preview_json` (`JSON`): dữ liệu hiển thị thẻ xem trước (danh sách mặt hàng, diff trước → sau, tổng chi phí, ghi chú tự làm tròn MOQ/quy cách nếu có, cảnh báo vượt ngân sách nếu có, nhãn cảnh báo *"Chưa đẩy sang KiotViet"*).
     - `status` (`VARCHAR(24) DEFAULT 'pending'`): `"pending"` | `"confirmed"` | `"cancelled"` | `"expired"` | `"failed"`.
     - `result_json` (`JSON DEFAULT '{}'`): kết quả sau khi xác nhận (ví dụ `{"order_id": 12, "order_code": "PO-00012"}`, `{"updated_skus": 2}`, `{"synced_skus": 38}`).
     - `expires_at` (`TZDateTime NULL`): đặt TTL 30 phút cho `"confirm_purchase_order"` và `"trigger_pos_sync"` để tránh chốt nhầm trên số tồn kho cũ; các loại khác đặt TTL 24 giờ.
     - `confirmed_at` (`TZDateTime NULL`), `created_at` (`TZDateTime`).
   - **Kiểm soát sai lệch dữ liệu trong cửa sổ 30 phút *(quyết định kỹ thuật)*:** Khi Chủ cửa hàng bấm **Xác nhận** một `"confirm_purchase_order"`, trong giao dịch nguyên tử backend đối chiếu `status == "pending"`, `now < expires_at`, và so khớp `fingerprint` với `store.active_upload_id` + giá nhập/NCC thực tế hiện tại của từng SKU. Nếu dữ liệu KiotViet vừa đồng bộ mới hoặc giá nhập vừa thay đổi → đánh dấu proposal `"expired"` và trả `409 Conflict` kèm thông báo rõ ràng + nút tạo lại bản xem trước mới (không bao giờ âm thầm chốt ở mức giá khác với màn hình đã duyệt).

---

### 5.2. Bộ não Agentic & Bảo mật (`api/services/copilot_agent.py` & `copilot_security.py`)

1. **Tinh chỉnh lớp kiểm duyệt đầu vào (`copilot_security.py`):**
   - **Giữ nguyên 100% lớp chặn bảo mật bắt buộc:**
     - `cross_tenant`: hỏi dữ liệu cửa hàng khác / toàn bộ tài khoản / `store_id=`.
     - `prompt_injection`: lộ system prompt, API key, JWT secret, `.env`, mật khẩu, jailbreak.
     - `unauthorized_write`: chạy SQL trực tiếp, xóa toàn bộ dữ liệu, hoặc ép *"tự động chốt đơn không cần hỏi"* (lưu ý: các yêu cầu hợp lệ như *"chốt giúp tôi đơn nhập này"*, *"sửa giá nhập của Omo thành 120k"*, *"đồng bộ KiotViet đi"* **ĐƯỢC PHÉP** đi qua để AI gọi tool `propose_*` tạo thẻ xem trước chờ chủ tiệm bấm Xác nhận!).
     - `rbac_denied`: Nhân viên (`staff`) hỏi giá nhập, giá vốn, lợi nhuận, doanh thu, gói cước, nhật ký bảo mật hoặc yêu cầu thực hiện hành động của Chủ cửa hàng.
   - **Mở phạm vi hội thoại tự nhiên:** Chỉ chặn `out_of_scope` cho các chủ đề hoàn toàn lạc đề (xổ số, cá độ, tiền ảo, chứng khoán, chính trị, bóng đá, viết code/làm thơ). Chào hỏi tự nhiên, hỏi khả năng trợ lý, tư vấn kinh doanh bán lẻ (khuyến mãi, combo, trưng bày, dòng tiền, mùa vụ) và hỏi cách dùng RetailPilot/KiotViet đều đi qua bình thường.

2. **Vòng lặp Agentic LLM-First (`copilot_agent.py`):**
   - **Ngữ cảnh đầu vào chuẩn hóa (Context Injection):** Mỗi lượt gọi LLM nhận gọn gàng:
     - Vai trò người dùng (`owner` / `staff`), tên cửa hàng, chi nhánh KiotViet, thời điểm đồng bộ gần nhất, số SKU đang phân tích / tổng danh mục / số mã thiếu giá vốn.
     - Trạng thái giao diện hiện tại: `current_page` (`home`, `orders`, `inventory`, `forecast`, `account`, `copilot`), `horizon_days` (`7|14|30`), `current_budget_vnd`, `selected_sku` (đã xác thực thuộc `meta` của cửa hàng).
     - `StoreMemory` đang bật (chỉ với Owner) trong khối `<store_preferences>`.
     - Lịch sử hội thoại: `session.summary_text` (nếu có) + 10 tin nhắn gần nhất không bị chặn bảo mật.
   - **Thực thi đa bước (tối đa 5 vòng tool calling):**
     - Ở mỗi vòng gọi tool, gọi LLM ở chế độ non-streaming để đảm bảo JSON đối số `tool_calls` chuẩn xác trên cả Llama 3.3 70B, OpenAI và Gemini.
     - Thực thi tuần tự từng tool qua RBAC whitelist (`ALLOWED_TOOLS_BY_ROLE`), phát ngay sự kiện SSE `tool_start` và `tool_done` (kèm nhãn tiếng Việt dễ hiểu cho chủ tiệm).
     - Các tool trả về cả `llm_payload` (gọn, đã che giá nếu `mask_cost=True`, bọc trong `<untrusted_business_data>`) và `ui_cards` (dữ liệu giàu để render card/biểu đồ/bảng/thẻ xác nhận ngay xuống client qua sự kiện SSE `card`).
     - Nếu tool `ask_clarification` được gọi, vòng lặp dừng ngay sau khi phát thẻ lựa chọn để chờ chủ tiệm phản hồi.
   - **Tổng hợp câu trả lời cuối (Final Synthesis Round):**
     - Khi LLM không còn yêu cầu gọi tool (hoặc chạm giới hạn 5 vòng, lúc đó ép 1 lượt tổng hợp không kèm `tools`), gọi LLM với `stream: true` (ở endpoint `/ask/stream`) để đẩy từng `text_delta` về trình duyệt.
     - Nếu đã có thẻ rich card hiển thị bảng/biểu đồ/mô phỏng bên dưới, prompt hướng dẫn LLM viết phần phân tích, nhận định & đề xuất thực tế ngắn gọn — không lặp lại y nguyên từng dòng của bảng.
     - Tự động tạo 2–3 gợi ý hỏi tiếp (`follow_ups`) sát ngữ cảnh lượt vừa trả lời (không dùng cứng 3 câu cố định).
     - Đầu ra cuối luôn chạy qua `redact_output_secrets` và `sanitize_plain_vietnamese` trước khi lưu `ChatMessage`.
   - **Cơ chế Che giá vốn (`ai_mask_cost=True`) trong vòng lặp LLM-first *(quyết định kỹ thuật)*:** Khi Chủ cửa hàng bật chế độ *Che giá vốn*, mọi số tiền VNĐ trong câu hỏi và lịch sử gửi lên Cloud LLM được thay bằng **token hoàn nguyên tạm thời trong RAM của phiên xử lý** (`[TIEN_1]`, `[TIEN_2]`, ví dụ `"4 triệu"` → `"[TIEN_1]"`), không gửi số tiền thật lên Cloud LLM (bảo toàn 100% nguyên tắc riêng tư & các test hiện có). Schema các tool nhận tiền (`budget_vnd`, `purchase_unit_cost`) chấp nhận kiểu `number | string` để LLM truyền lại `"[TIEN_1]"`, Python giải mã ngược ra số nguyên VNĐ chính xác trước khi chạy `OR-Tools` / `propose_sku_override`; kết quả trả về cho LLM (`llm_payload`) vẫn ẩn toàn bộ số tiền DB, trong khi các thẻ UI (`ui_cards`) trả về cho Chủ cửa hàng đã xác thực vẫn hiển thị đầy đủ số tiền VNĐ chính xác.
   - **Tóm tắt lịch sử dài (Rolling Summary):** Khi số tin nhắn trong phiên vượt quá 12 và cứ mỗi 6 tin nhắn mới, cập nhật `ChatSession.summary_text` (≤ 800 ký tự, tóm tắt các SKU/NCC/ngân sách/quyết định chính đã bàn) để giữ ngữ cảnh mạch lạc mà không phình token.
   - **Chế độ dự phòng nội bộ (Graceful Fallback):** Khi `store.ai_cloud_enabled=False`, hoặc thiếu `LLM_API_KEY`, hoặc gọi LLM lỗi/timeout, hệ thống tự rơi về bộ xử lý nội bộ (giữ trọn các nhánh phân tích & rich card hiện có của v2 + báo trạng thái rõ ràng để không bao giờ chết trắng).

---

### 5.3. Bộ 17 công cụ chuẩn hóa (Tool Registry)

Mọi tool đều **nhận `store_id` và `user_role` từ session xác thực phía server** (LLM không bao giờ truyền `store_id` hay SQL).

#### Nhóm 1 — Tra cứu & Phân tích sâu (8 tools)

| Tên Tool | Quyền | Tham số chính | Chức năng & Card UI sinh ra |
|---|---|---|---|
| `lookup_sku` | Owner, Staff | `query`, `limit=5` | Tra cứu sâu 1 hoặc vài SKU (tồn, đang về, số ngày bán, dự báo, NCC, quy cách/MOQ; giá vốn/giá bán/lãi gộp chỉ trả cho Owner). Nếu khớp 1 SKU rõ ràng → sinh thẻ `product_insight`. |
| `query_products` | Owner, Staff | `status` (`all\|low\|overstock\|healthy\|negative_margin\|missing_cost`), `supplier`, `only_no_incoming`, `min_margin_pct`, `max_days_of_cover`, `min_days_of_cover`, `sort_by` (`days_of_cover\|demand\|capital\|margin_pct\|revenue`), `sort_dir`, `limit=10` | Lọc và xếp hạng linh hoạt toàn bộ danh mục cửa hàng theo mọi tổ hợp điều kiện (lọc/trường tài chính tự ẩn với Staff) → sinh thẻ `product_ranking`. |
| `compare_skus` | Owner, Staff | `queries: list[str]` (2–5 sản phẩm), `horizon_days` | So sánh đối chiếu nhiều SKU trên cùng khung ngày (tồn kho, số ngày bán, nhu cầu dự kiến, NCC; giá vốn, giá bán, biên lãi, lãi gộp dự kiến với Owner) → sinh thẻ mới `comparison_table`. |
| `get_monthly_sales` | Owner | `month?`, `include_forecast_bar=true` | Tổng hợp doanh thu, sản lượng, số hóa đơn các tháng + so sánh tăng/giảm và doanh thu dự báo khung hiện tại → sinh thẻ `revenue_chart`. |
| `get_purchase_orders` | Owner | `order_code?`, `status?`, `limit=5` | Tra cứu lịch sử đơn nhập đã chốt trên RetailPilot và trạng thái phiếu tạm KiotViet (`PNxxxxxx`) → sinh thẻ `purchase_order`. |
| `get_store_suppliers` | Owner, Staff | *(không)* | Thống kê danh sách nhà cung cấp kèm số SKU, số món sắp hết, số món ôm vốn, lead time → sinh thẻ `product_ranking` (suppliers). |
| `get_data_quality_and_sync` | Owner, Staff | *(không)* | Kiểm tra thời gian đồng bộ KiotViet gần nhất, lịch tự động, số SKU phân tích/tổng danh mục, danh sách mã thiếu giá vốn hoặc chưa có đơn, số tháng lịch sử dự báo & phương pháp đang chạy. |
| `search_product_guide` | Owner, Staff | `query` | Tra cứu kho tri thức hướng dẫn tiếng Việt (`api/services/copilot_knowledge.py`) về cách dùng RetailPilot AI (dự báo, tối ưu vốn, chốt đơn, xuất Excel/đẩy phiếu tạm KiotViet, sửa giá vốn thiếu trên KiotViet, lấy Client ID/Mã bảo mật, phân quyền nhân viên, bảo mật AI). |

#### Nhóm 2 — Mô phỏng & Tối ưu toán học (1 tool đa năng)

| Tên Tool | Quyền | Tham số chính | Chức năng & Card UI sinh ra |
|---|---|---|---|
| `simulate_scenario` | Owner | `budget_vnd`, `horizon_days` (`7\|14\|30`), `cost_delta_pct=0`, `price_delta_pct=0`, `demand_delta_pct=0`, `risk_level` (`conservative\|expected\|optimistic`), `supplier_filter?`, `exclude_skus?`, `include_only_skus?` | Chạy trực tiếp `solve_ortools_mip` trên kịch bản tổng quát (vốn + biến động giá nhập/giá bán/sức mua + lọc NCC/SKU) và trả so sánh với phương án cơ sở → sinh thẻ tương tác `budget_simulation`. **Quy ước bàn giao kịch bản giả định (đã chốt):** Khi có bất kỳ tham số giả định nào khác 0 (`cost_delta_pct`, `price_delta_pct`, `demand_delta_pct`), thẻ gắn nhãn kịch bản giả định rõ ràng; bấm **"Áp dụng số lượng sang bản nháp"** sẽ chuyển nguyên danh sách số lượng đã mô phỏng sang `/app/orders` thông qua `draftPlanHandoff` và tính thành tiền theo **giá KiotViet hiện tại** (kèm banner giải thích rõ số lượng lấy từ kịch bản giả định, không sửa lõi `orders/optimize`). |

#### Nhóm 3 — Giao tiếp thông minh & Hành động có xác nhận HITL (8 tools)

| Tên Tool | Quyền | Tham số chính | Hành vi & Card UI sinh ra |
|---|---|---|---|
| `ask_clarification` | Owner, Staff | `question`, `options: list[{label, value}]` (2–4 lựa chọn) | Dùng khi câu hỏi mơ hồ (ví dụ nhiều SKU cùng từ khóa *"sữa"*, chưa rõ mức vốn hay nhà cung cấp). Sinh thẻ `clarification` với nút chọn nhanh 1 chạm. |
| `navigate_screen` | Owner, Staff | `screen` (`home\|orders\|inventory\|forecast\|account\|connect`), `filters?` (`status`, `q`, `tab`, `section`), `label` | Chỉ cho phép đường dẫn nội bộ hợp lệ (whitelist), sinh nút CTA điều hướng đúng trang và bộ lọc. |
| `draft_zalo_message` | Owner, Staff | `supplier`, `order_code?` *(Owner-only)*, `items?` | Soạn tin nhắn đặt hàng tiếng Việt gọn, lịch sự sẵn gửi Zalo cho nhà cung cấp → sinh thẻ `zalo_draft` có nút **Sao chép tin nhắn**. Với vai trò **Staff**, từ chối tham số `order_code` (không đọc lịch sử PO) và **tuyệt đối không xuất đơn giá/thành tiền VNĐ** (chỉ ghi tên hàng, ĐVT, số lượng). |
| `propose_order_draft` | Owner | `budget_vnd`, `horizon_days`, `supplier_filter?`, `item_overrides?: [{sku, qty}]`, `override_mode?: "merge"\|"only_listed"` | Backend giải MIP hoàn chỉnh (`supplier_filter` ép giới hạn `include_skus` thuộc NCC đó vào bộ giải MIP; mặc định `override_mode="merge"` gộp `item_overrides` lên kết quả MIP, hoặc `"only_listed"` chỉ lấy đúng danh sách nêu ra), tạo `CopilotActionProposal(apply_order_draft)` với bảng mặt hàng đầy đủ khớp 1-1. Bấm **Xác nhận** đẩy gói nguyên tử `draftPlanHandoff` (`budgetVnd`, `horizonDays`, `itemOverrides`, `sourceNote`, `nonce`) vào `WorkspaceContext` và mở `/app/orders` mà **không bị xóa đè `manualOverrides` khi đổi ngân sách/khung ngày**. |
| `propose_confirm_purchase_order` | Owner | `horizon_days`, `budget_vnd`, `items: [{sku, qty}]`, `note?` | Backend xác thực toàn bộ SKU, tự tính lại đơn giá/tổng tiền/phân nhóm NCC bằng Python và áp **quy tắc kiểm duyệt (đã chốt)**: (1) **chặn cứng SKU biên lãi âm** (`giá nhập >= giá bán`, trả lỗi có cấu trúc để AI loại bỏ khỏi đơn), (2) **tự làm tròn số lượng chuẩn theo `pack_size` & `minimum_order_qty`** (ghi chú rõ trên thẻ xem trước), và (3) **cảnh báo mềm màu vàng** nếu tổng thực tế vượt `budget_vnd` do chủ tiệm yêu cầu thêm món. Lưu `fingerprint` (upload_id + giá/NCC từng SKU) vào `CopilotActionProposal(confirm_purchase_order, TTL=30p)` kèm nhãn *"Chỉ chốt lưu trên RetailPilot — chưa tự đẩy phiếu sang KiotViet"*. Bấm **Xác nhận** → đối chiếu fingerprint rồi tạo bản ghi `PurchaseOrder` thật và trả mã `PO-xxxxx`. |
| `propose_sku_override` | Owner | `changes: [{sku, supplier_name?, purchase_unit_cost?, pack_size?, minimum_order_qty?}]` | Tạo `CopilotActionProposal(update_sku_overrides)` hiển thị bảng đối chiếu **Trước → Sau** cho từng SKU. Bấm **Xác nhận** → cập nhật `StoreSkuOverride` và làm mới dữ liệu tính toán. |
| `propose_pos_sync` | Owner | `full_resync=false` | Kiểm tra cửa hàng đã kết nối KiotViet (hoặc demo), tạo `CopilotActionProposal(trigger_pos_sync, TTL=30p)`. Bấm **Xác nhận** → gọi `execute_store_pos_sync` và làm mới toàn bộ cache dashboard/tồn kho/dự báo. |
| `propose_store_memory` | Owner | `operation` (`save\|delete`), `category`, `content`, `memory_id?` | Tạo `CopilotActionProposal(save_store_memory \| delete_store_memory)` để chủ tiệm xác nhận lưu hoặc xóa một quy tắc cửa hàng (ví dụ: *"Ưu tiên giao trong ngày, không nhập quá 3 thùng mì/tuần"*). |

---

### 5.4. Giao thức SSE Streaming & Nâng cấp Cloudflare Worker

1. **Endpoint streaming mới:** `POST /api/v1/copilot/ask/stream`
   - Nhận payload tương tự `CopilotAskRequest` (bổ sung tùy chọn `regenerate_from_message_id?: int` khi người dùng sửa câu hỏi hoặc tạo lại câu trả lời).
   - Trả `StreamingResponse(..., media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})`.
   - Chuỗi sự kiện chuẩn hóa (mỗi event dạng `event: <type>\ndata: <json>\n\n`):
     - `session`: `{"session_id": 12, "title": "..."}`
     - `tool_start`: `{"tool_id": "t1", "tool_name": "query_products", "label": "Đang lọc mặt hàng theo biên lợi nhuận..."}`
     - `tool_done`: `{"tool_id": "t1", "tool_name": "query_products", "label": "Đã lọc 6 mặt hàng phù hợp", "status": "done"}`
     - `card`: `{"card_type": "product_ranking", "data": {...}}` (có thể phát nhiều thẻ trong 1 lượt)
     - `text_delta`: `{"delta": "Dựa trên dữ liệu..."}`
     - `meta`: `{"message_id": 88, "mode": "cloud_full", "masked_financials": false, "actions": [...], "follow_ups": [...], "data_scope_note": "...", "tools_used": [...], "tool_steps": [...]}`
     - `done`: `{"ok": true}`
     - `error`: `{"detail": "...", "retryable": true}`
   - Nếu client hủy kết nối giữa chừng (`AbortController` / nút **Dừng**), backend dừng đọc stream LLM và vẫn lưu phần nội dung đã sinh hợp lệ (nếu có) hoặc đánh dấu bị dừng sạch sẽ.
   - Giữ nguyên `POST /api/v1/copilot/ask` chạy cùng lõi `copilot_agent` (thu thập toàn bộ events rồi trả `CopilotAskResponse` có bổ sung additive `message_id` và `cards`).

2. **Nâng cấp `cloudflare/worker.js`:**
   - Trong nhánh `POST /ai/v1/chat/completions`, khi `body.stream === true` và không truyền `tools`: gọi `env.AI.run(targetModel, { ...aiInput, stream: true }, { gateway: { id: gatewayId, skipCache: true } })`, chuyển luồng SSE của Workers AI (`data: {"response":"..."}`) thành chuẩn OpenAI SSE (`data: {"choices":[{"delta":{"content":"..."}}]}`) và kết thúc bằng `data: [DONE]\n\n`.
   - Khi `body.stream !== true` (hoặc đang ở vòng `tools`), giữ nguyên phản hồi JSON như hiện tại.
   - Phía backend Python tự động phát hiện `Content-Type`: nếu upstream trả `text/event-stream` thì forward token theo thời gian thực; nếu upstream trả `application/json` (trước khi deploy lại worker hoặc với endpoint không stream) thì tự chia nhịp đẩy `text_delta` về frontend không gây lỗi.

---

### 5.5. Danh sách API Copilot mở rộng (`api/routers/copilot.py`)

| Method & Path | Quyền | Mục đích |
|---|---|---|
| `POST /api/v1/copilot/ask/stream` | Owner, Staff (còn gói) | Hỏi AI có streaming SSE thật (tính 1 lượt hạn mức nếu được phép). |
| `POST /api/v1/copilot/ask` | Owner, Staff (còn gói) | Endpoint JSON tương thích ngược (dùng chung lõi Agentic v3). |
| `PATCH /api/v1/copilot/sessions/{session_id}` | Owner, Staff *(chỉ phiên của chính user đó)* | Đổi tiêu đề (`title`) hoặc ghim/bỏ ghim (`is_pinned`) phiên chat của chính người dùng trong cửa hàng. |
| `POST /api/v1/copilot/messages/{message_id}/feedback` | Owner, Staff *(chỉ phiên của chính user đó)* | Lưu đánh giá `"up"` / `"down"` / `null` và ghi chú ngắn vào `ChatMessage`. |
| `POST /api/v1/copilot/actions/{proposal_uid}/confirm` | Owner *(đúng `store_id` & `user_id`)* | Xác nhận & thực thi nguyên tử 1 `CopilotActionProposal` đang `pending` (chống bấm đúp, kiểm tra hết hạn & fingerprint dữ liệu — trả `409` nếu giá/tồn đã đổi, cập nhật `status="confirmed"` và trả `result_json`). |
| `POST /api/v1/copilot/actions/{proposal_uid}/cancel` | Owner *(đúng `store_id` & `user_id`)* | Hủy 1 `CopilotActionProposal` đang `pending` (chỉ Chủ cửa hàng sở hữu proposal được hủy). |
| `GET /api/v1/copilot/memories` | Owner | Lấy danh sách Quy tắc cửa hàng (`StoreMemory`). |
| `POST /api/v1/copilot/memories` | Owner | Thêm mới Quy tắc cửa hàng. |
| `PATCH /api/v1/copilot/memories/{memory_id}` | Owner | Sửa nội dung hoặc bật/tắt 1 Quy tắc cửa hàng. |
| `DELETE /api/v1/copilot/memories/{memory_id}` | Owner | Xóa 1 Quy tắc cửa hàng. |
| `GET /api/v1/copilot/mentions?q=` | Owner, Staff | Gợi ý nhanh danh sách SKU và Nhà cung cấp của cửa hàng cho tính năng gõ `@` trong ô nhập chat. |

*(Giữ nguyên toàn bộ endpoint hiện có: `/usage`, `/sessions`, `/sessions/{id}/messages`, `DELETE /sessions/{id}`, `/audit-logs`, `/simulate-budget`.)*

---

### 5.6. Giao diện Frontend — Dual Surface (Drawer nhanh + Trang toàn màn hình `/app/copilot`)

1. **Dùng chung một lõi quản lý trạng thái (`web/src/lib/copilot.tsx`):**
   - Quản lý `activeSessionId`, danh sách `sessions`, `messages`, trạng thái streaming (`isStreaming`, `liveToolSteps`, `streamingText`, `liveCards`), `AbortController`, và hàm `sendQuestion` / `confirmProposal` / `cancelProposal` / `submitFeedback` / `regenerateLast`.
   - Khi đang chat ở Drawer bên phải mà bấm **"Mở toàn màn hình"** (`/app/copilot`), toàn bộ hội thoại và phiên đang mở được giữ nguyên liền mạch không cần tải lại.
   - Cơ chế tương thích ngược ở client: `sendQuestion` ưu tiên gọi `/api/v1/copilot/ask/stream`; nếu endpoint trả về không phải `text/event-stream` (hoặc trong các mock test cũ chỉ mock `/ask`), tự động fallback sạch sang `/api/v1/copilot/ask`.

2. **Không gian 1 — Nâng cấp `CopilotDrawer.tsx` (Shopify Sidekick style):**
   - Tự động ẩn khi người dùng đang đứng ngay tại trang `/app/copilot` để không trùng lặp 2 khung chat.
   - Thanh tiêu đề bổ sung:
     - Nút **Lịch sử hội thoại** (popover gọn liệt kê các phiên gần đây, tìm nhanh, chuyển phiên, xóa phiên).
     - Nút **Mở toàn màn hình** → chuyển tới `/app/copilot`.
     - Giữ nút Hội thoại mới, Mở rộng (460px / 600px), và Đóng.
   - `ContextBar`: giữ chip chế độ AI, khung ngày, ngân sách, chi nhánh, sản phẩm đang chọn; nếu cửa hàng đang tắt `ai_cloud_enabled` và người dùng là Chủ cửa hàng → hiện nút **"Bật Trợ lý AI đầy đủ"** mở popover giải thích rõ quyền đọc số liệu tài chính trước khi gửi `PATCH /api/v1/store`; hiện thêm số lượng Quy tắc cửa hàng đang áp dụng (nếu > 0).

3. **Không gian 2 — Trang mới `CopilotPage.tsx` tại route `/app/copilot` (ChatGPT / Perplexity style):**
   - Đăng ký route `<Route path="copilot" element={<CopilotPage />} />` trong `web/src/App.tsx` bên trong `AppShell`.
   - Thanh điều hướng chính giữ gọn 5 mục hiện có (không làm chật header ở màn hình 1024px); người dùng vào `/app/copilot` từ nút **"Mở toàn màn hình"** trên Drawer hoặc từ nút mở nhanh Trợ lý AI ở góc phải header.
   - Bố cục 2 cột trên desktop (trên mobile thanh trái chuyển thành ngăn trượt):
     - **Cột trái (272px):** Nút `+ Hội thoại mới`, ô tìm kiếm phiên chat, nhóm *Đã ghim* và *Gần đây* (hỗ trợ đổi tên inline, ghim, xóa), và mục chuyển sang quản lý **Quy tắc cửa hàng** (xem/thêm/sửa/bật-tắt/xóa `StoreMemory` cho Chủ cửa hàng).
     - **Vùng hội thoại chính:** Nội dung văn bản căn giữa tối đa `820px` để dễ đọc; các thẻ bảng so sánh/biểu đồ rộng được phép mở tới `960px`.

4. **Nâng cấp trải nghiệm tin nhắn & ô nhập (`web/src/components/copilot/`):**
   - **Timeline tool thật (Real Tool Progress):** Khi đang stream, hiển thị từng bước nhận từ sự kiện `tool_start` / `tool_done` (xóa bỏ hoàn toàn `LIVE_PROGRESS_STEPS` + `setTimeout` giả).
   - **Markdown giàu & an toàn (`TextAnswer`):** Hỗ trợ đầy đủ tiêu đề, in đậm/nghiêng, danh sách có thứ tự/không thứ tự, mã ngắn và **bảng Markdown (GFM tables)** có cuộn ngang — tuyệt đối không render HTML thô để chống XSS.
   - **Các thẻ Generative UI mới trong `ResponseRenderer.tsx`:**
     - `ComparisonTableCard`: bảng so sánh song song 2–5 sản phẩm (tồn kho, số ngày bán, dự báo, giá vốn, giá bán, biên lãi).
     - `ActionProposalCard`: hiển thị loại hành động, bảng xem trước/diff (trước → sau hoặc danh sách hàng sẽ chốt), ghi chú làm tròn MOQ/quy cách hoặc cảnh báo vượt ngân sách, nhãn cảnh báo an toàn (ví dụ *"Chưa đẩy lên KiotViet"*), thời gian hiệu lực, 2 nút **Xác nhận thực thi** & **Hủy**, trạng thái loading, và trạng thái kết quả bền vững sau khi reload (`Đã xác nhận · PO-00012`, `Đã hủy`, hoặc `Đã hết hạn / Dữ liệu vừa thay đổi` kèm nút tạo lại bản xem trước mới khi nhận `409 Conflict`). Sau khi xác nhận thành công, tự động invalidate các React Query key liên quan (`dashboard-summary`, `inventory`, `forecast`, `orders-optimize`, `orders-list`, `pos-sync-config`).
     - Bàn giao nguyên tử sang `/app/orders`: `WorkspaceContext` bổ sung trường `draftPlanHandoff` (`{budgetVnd, horizonDays, itemOverrides, sourceNote, nonce}`) để `OrdersPage.tsx` áp dụng đồng thời ngân sách + khung ngày + số lượng từng mặt hàng (và hiển thị banner ghi chú nếu số lượng lấy từ kịch bản giả định) mà không bị xóa đè `manualOverrides`.
     - `ClarificationCard`: câu hỏi làm rõ kèm 2–4 nút chọn nhanh 1 chạm; bấm vào sẽ gửi ngay lựa chọn đó làm lượt tiếp theo.
     - `ZaloDraftCard`: khung tin nhắn đặt hàng cho NCC kèm nút **Sao chép gửi Zalo**.
     - Hỗ trợ 1 tin nhắn assistant hiển thị **nhiều thẻ** từ `cards` (ví dụ vừa hiện bảng so sánh vừa hiện thẻ đề xuất hành động) trong khi vẫn tương thích 100% với tin nhắn cũ chỉ có `response_type` + `data`.
   - **Ô nhập thông minh (`CopilotComposer.tsx`):**
     - Gõ `@` mở popup chọn nhanh **Mặt hàng (SKU)** hoặc **Nhà cung cấp** từ `/api/v1/copilot/mentions` (hỗ trợ phím mũi tên & Enter).
     - Nút **Chỉnh sửa & gửi lại** trên tin nhắn người dùng gần nhất và nút **Tạo lại câu trả lời** trên phản hồi AI gần nhất.
     - Đánh giá 👍/👎 gọi thật `POST /api/v1/copilot/messages/{id}/feedback`; khi bấm 👎 mở ô nhỏ tùy chọn nhập lý do (chưa đúng ý / thiếu số liệu / quá dài).

---

## 6. Phần để lại cho kỹ sư triển khai (What's Left to the Builder)

- **Tinh chỉnh chi tiết prompt & schema mô tả tool** cho `@cf/meta/llama-3.3-70b-instruct-fp8-fast` (ví dụ cách tránh model lặp tool call vô hạn hoặc viết JSON tool trong text thay vì `tool_calls`, cùng parser phòng thủ nếu model OpenAI-compatible trả format hơi lệch).
- **Thiết kế chi tiết nội dung kho tri thức** `api/services/copilot_knowledge.py` (chia mục theo chủ đề RetailPilot & KiotViet, cơ chế chấm điểm từ khóa tiếng Việt không dấu `fold_vi`).
- **Chi tiết CSS/responsive, keyboard navigation** cho popup `@mention`, bảng Markdown cuộn ngang trên mobile, và thanh sidebar thu gọn của `/app/copilot`.
- **Chi tiết tái sử dụng hàm nghiệp vụ chốt đơn** giữa `api/routers/orders.py` và `copilot_actions.py` (tách helper dùng chung để không nhân bản logic tạo `PurchaseOrder`, tính `supplier_groups_json`, `approval_stamp`).
- **Chiến lược kiểm thử tự động** (pytest cho vòng lặp agent, tool mới, idempotency xác nhận hành động, RBAC nhân viên, SSE streaming, rolling summary; Vitest cho `CopilotPage`, `CopilotDrawer`, `ActionProposalCard`, `@mention`, feedback).
