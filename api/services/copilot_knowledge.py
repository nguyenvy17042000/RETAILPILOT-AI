"""Curated Vietnamese Knowledge Base for RetailPilot AI & KiotViet product guidance."""
from __future__ import annotations

import re
import unicodedata
from typing import Any


def _fold_vi(text: str) -> str:
    """Normalize Vietnamese text into lowercase ASCII-folded searchable form (mirrors copilot_tools.fold_vi)."""
    s = str(text or "").strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFKD", s)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip()


_STOPWORDS = frozenset(
    {
        "la",
        "gi",
        "cua",
        "va",
        "cho",
        "voi",
        "nhu",
        "the",
        "nao",
        "dau",
        "cach",
        "lam",
        "sao",
        "toi",
        "ban",
        "co",
        "khong",
        "duoc",
        "bi",
        "tren",
        "trong",
        "ve",
        "de",
        "khi",
        "thi",
        "mot",
        "cac",
        "nhung",
        "nay",
        "do",
        "o",
        "tu",
        "hay",
        "giup",
        "em",
        "anh",
        "chi",
    }
)


KNOWLEDGE_ARTICLES: tuple[dict[str, Any], ...] = (
    {
        "id": "kiotviet_connect",
        "title": "Kết nối KiotViet, lấy Client ID, Mã bảo mật và chọn chi nhánh",
        "summary": "Hướng dẫn 4 bước lấy Tên gian hàng, Client ID, Mã bảo mật từ KiotViet và chọn đúng chi nhánh trên RetailPilot AI.",
        "content": (
            "Để kết nối KiotViet với RetailPilot AI, bạn làm theo 4 bước:\n"
            "1. Đăng nhập trang quản lý KiotViet trên máy tính bằng tài khoản chủ gian hàng, bấm biểu tượng Thiết lập (bánh răng góc phải trên) rồi chọn Thiết lập cửa hàng.\n"
            "2. Nhìn cột menu bên trái, bấm vào mục Thiết lập kết nối API (nếu chưa thấy, liên hệ nhân viên KiotViet để bật quyền kết nối).\n"
            "3. Nếu đã có sẵn Client ID và Mã bảo mật thì sao chép dùng ngay. Nếu ô Mã bảo mật còn trống, bấm Tạo mã bảo mật (lưu ý: không bấm tạo lại nếu gian hàng đang kết nối với phần mềm khác).\n"
            "4. Vào trang Kết nối KiotViet (/app/connect) trên RetailPilot AI, dán đúng 3 thông tin: Tên gian hàng (phần chữ trước .kiotviet.vn, ví dụ taphoacolan), Client ID và Mã bảo mật.\n"
            "Sau khi xác thực thành công, chọn đúng 1 chi nhánh KiotViet cần phân tích (mỗi cửa hàng RetailPilot quản lý độc lập 1 chi nhánh) rồi bấm bắt đầu đồng bộ lần đầu."
        ),
        "related_path": "/app/connect",
        "keywords": (
            "ket noi kiotviet",
            "client id",
            "ma bao mat",
            "ten gian hang",
            "chon chi nhanh",
            "thiet lap ket noi api",
            "kiotviet.vn",
            "tao ma bao mat",
        ),
    },
    {
        "id": "sync_and_missing_cost",
        "title": "Đồng bộ tự động, kiểm tra chất lượng dữ liệu và bổ sung Giá vốn thiếu trên KiotViet",
        "summary": "Cách cài lịch đồng bộ hằng đêm, đọc báo cáo chất lượng dữ liệu và điền bổ sung Giá vốn cho các mặt hàng bị bỏ qua.",
        "content": (
            "RetailPilot AI hỗ trợ đồng bộ dữ liệu tự động hằng đêm theo khung giờ bạn chọn (20h–06h) trong mục Cài đặt -> Kết nối KiotViet (/app/settings?section=kiotviet), "
            "đồng thời Chủ cửa hàng có thể bấm Đồng bộ lại bất cứ lúc nào (hoặc yêu cầu Trợ lý AI tạo thẻ xem trước đồng bộ).\n"
            "Mỗi lần đồng bộ, hệ thống tự kiểm tra chất lượng dữ liệu và phân loại rõ: số mặt hàng đủ điều kiện phân tích, mặt hàng chưa có hóa đơn bán, và mặt hàng thiếu Giá vốn.\n"
            "Nếu có mặt hàng bị bỏ qua do thiếu Giá vốn:\n"
            "1. Mở KiotViet -> Hàng hóa -> Danh mục -> tìm sản phẩm bị thiếu -> nhập đúng Giá vốn hiện tại (hoặc tạo phiếu nhập hàng có đơn giá nhập).\n"
            "2. Quay lại RetailPilot AI bấm Đồng bộ lại để hệ thống đưa sản phẩm vào dự báo và chia vốn.\n"
            "3. Ngoài ra, Chủ cửa hàng có thể cập nhật nhanh giá nhập, quy cách hoặc nhà cung cấp ngay trong RetailPilot (ở màn hình Lên đơn nhập hoặc nhờ Trợ lý AI tạo thẻ cập nhật thông số mặt hàng)."
        ),
        "related_path": "/app/settings?section=kiotviet",
        "keywords": (
            "dong bo tu dong",
            "dong bo hang dem",
            "chat luong du lieu",
            "thieu gia von",
            "bo sung gia von",
            "gia von thieu",
            "mat hang bi bo qua",
            "dong bo lai kiotviet",
            "cap nhat gia von",
        ),
    },
    {
        "id": "demand_forecast",
        "title": "Cách hệ thống dự báo nhu cầu bán hàng 7 ngày, 14 ngày và 30 ngày",
        "summary": "Giải thích cách RetailPilot AI tính sức bán dự kiến, số ngày đủ bán và cảnh báo sắp hết hoặc ôm vốn.",
        "content": (
            "RetailPilot AI dự báo nhu cầu bán hàng dựa trực tiếp trên lịch sử hóa đơn bán lẻ đã đồng bộ từ KiotViet của chính cửa hàng bạn:\n"
            "- Hệ thống tổng hợp sản lượng bán thực tế theo từng tháng hoàn chỉnh, nhận diện xu hướng tăng/giảm gần đây và nhịp bán từng mặt hàng để ước tính lượng bán dự kiến cho 3 khung kế hoạch: 7 ngày, 14 ngày và 30 ngày.\n"
            "- Càng có nhiều tháng lịch sử hóa đơn, mức dự báo càng sát với thực tế bán hàng của tiệm.\n"
            "- Từ lượng tồn kho hiện tại cộng hàng đang về chia cho tốc độ bán mỗi ngày, hệ thống tính ra Số ngày đủ bán:\n"
            "  + Sắp hết hàng: còn dưới 5 ngày bán -> ưu tiên nhập bổ sung sớm.\n"
            "  + Ổn định: từ 5 đến 45 ngày bán.\n"
            "  + Đang ôm vốn (tồn lâu): trên 45 ngày bán -> nên hạn chế nhập thêm và cân nhắc xả hàng hoặc ghép combo."
        ),
        "related_path": "/app",
        "keywords": (
            "du bao nhu cau",
            "du bao ban hang",
            "7 ngay",
            "14 ngay",
            "30 ngay",
            "so ngay du ban",
            "sap het hang",
            "om von",
            "cach tinh du bao",
            "suc ban du kien",
        ),
    },
    {
        "id": "budget_optimization",
        "title": "Cách tối ưu chia vốn nhập hàng và quy tắc tự động chặn mã biên lãi âm",
        "summary": "Nguyên tắc hệ thống phân bổ ngân sách nhập hàng, làm tròn quy cách/số lượng đặt tối thiểu và tự động chặn sản phẩm nhập lỗ.",
        "content": (
            "Khi bạn chọn khung ngày (7/14/30 ngày) và mức vốn nhập hàng, tính năng gợi ý chia vốn của RetailPilot AI sẽ tính toán tự động trên toàn bộ danh mục đủ điều kiện:\n"
            "1. Ưu tiên giữ hàng bán chạy không bị đứt kho đồng thời tối đa hóa tổng lãi gộp trên mỗi đồng vốn bỏ ra.\n"
            "2. Tôn trọng điều kiện nhập thực tế của nhà cung cấp: tự động làm tròn theo bội số quy cách đóng gói (thùng, lốc, dây) và số lượng đặt tối thiểu.\n"
            "3. Không gợi ý nhập thêm các mặt hàng đang ôm vốn (tồn trên 45 ngày).\n"
            "4. Quy tắc chặn cứng biên lãi âm: mọi mặt hàng có giá nhập lớn hơn hoặc bằng giá bán (biên lãi âm hoặc bằng 0) sẽ bị hệ thống tự động chặn không cho đưa vào đơn nhập để bảo vệ dòng tiền cửa hàng. Bạn cần kiểm tra lại giá nhập hoặc giá bán trên KiotViet trước khi nhập lại các mã này."
        ),
        "related_path": "/app/orders",
        "keywords": (
            "toi uu chia von",
            "chia von nhap hang",
            "ngan sach nhap hang",
            "bien lai am",
            "chan ma bien lai am",
            "chan ma lo",
            "gia nhap cao hon gia ban",
            "quy cach dong goi",
            "moq",
            "so luong dat toi thieu",
        ),
    },
    {
        "id": "purchase_order_workflow",
        "title": "Quy trình lập bản nháp đơn nhập, chốt đơn nhập, xuất Excel chuẩn KiotViet và tạo phiếu nhập tạm",
        "summary": "Hướng dẫn từ lúc lập bản nháp, chốt lưu đơn nhập trên RetailPilot đến xuất Excel KiotViet hoặc tạo phiếu nhập tạm trên KiotViet.",
        "content": (
            "Quy trình nhập hàng chuẩn trên RetailPilot AI gồm 3 bước rõ ràng và an toàn:\n"
            "1. Lập bản nháp đơn nhập (/app/orders): chọn khung 7/14/30 ngày, nhập mức ngân sách (hoặc áp dụng kết quả mô phỏng từ Trợ lý AI), điều chỉnh lại số lượng từng món nếu cần rồi kiểm tra danh sách chia sẵn theo từng nhà cung cấp.\n"
            "2. Chốt đơn nhập: bấm Chốt đơn nhập (hoặc xác nhận trên thẻ xem trước của Trợ lý AI) để lưu đơn chính thức vào Lịch sử đơn nhập của RetailPilot AI. Lưu ý an toàn: việc chốt đơn trong khung chat chỉ lưu trên RetailPilot, tuyệt đối không tự đẩy sang KiotViet.\n"
            "3. Đưa sang KiotViet từ Lịch sử đơn nhập: Chủ cửa hàng có 2 lựa chọn chủ động:\n"
            "   - Xuất Excel chuẩn KiotViet: tải file mẫu nhập hàng để tải lên KiotViet.\n"
            "   - Tạo phiếu tạm trên KiotViet: tạo trực tiếp Phiếu nhập hàng ở trạng thái Phiếu tạm bên KiotViet để khi hàng về bạn chỉ cần đối chiếu và hoàn thành phiếu trên KiotViet."
        ),
        "related_path": "/app/orders",
        "keywords": (
            "ban nhap don nhap",
            "chot don",
            "don nhap po",
            "xuat excel",
            "excel chuan kiotviet",
            "day phieu tam",
            "phieu tam",
            "phieu nhap tam",
            "pnxxxxxx",
            "lich su don nhap",
            "gui sang kiotviet",
        ),
    },
    {
        "id": "role_permissions",
        "title": "Phân quyền tài khoản Chủ cửa hàng và Nhân viên",
        "summary": "Chi tiết quyền hạn khác nhau giữa tài khoản Chủ cửa hàng và Nhân viên khi xem dữ liệu và dùng Trợ lý AI.",
        "content": (
            "RetailPilot AI tách biệt chặt chẽ 2 vai trò tài khoản trong cùng một cửa hàng để bảo vệ số liệu tài chính nhạy cảm:\n"
            "- Chủ cửa hàng: có toàn quyền xem giá vốn, giá nhập, biên lãi, doanh thu, lịch sử đơn nhập, chạy mô phỏng chia vốn, xác nhận mọi hành động thay đổi dữ liệu (chốt đơn, sửa giá nhập/số lượng đặt tối thiểu, đồng bộ KiotViet), quản lý Quy tắc cửa hàng, xem nhật ký bảo mật Trợ lý AI và quản lý gói cước.\n"
            "- Nhân viên: chỉ được xem tồn kho, số ngày đủ bán, mặt hàng sắp hết/ôm vốn, so sánh sản phẩm (ẩn số tiền), danh sách nhà cung cấp, tình trạng đồng bộ/chất lượng dữ liệu, tra cứu hướng dẫn và soạn tin nhắn Zalo đặt hàng không kèm đơn giá hay thành tiền.\n"
            "- Cô lập hội thoại: lịch sử chat Trợ lý AI được tách riêng theo từng tài khoản đăng nhập; nhân viên không thể xem, sửa, xóa phiên chat hay xác nhận/hủy đề xuất hành động của Chủ cửa hàng."
        ),
        "related_path": "/app/settings",
        "keywords": (
            "phan quyen",
            "tai khoan nhan vien",
            "chu cua hang",
            "staff",
            "owner",
            "quyen nhan vien",
            "bao mat nhan vien",
            "an gia von nhan vien",
            "tach lich su chat",
        ),
    },
    {
        "id": "ai_privacy_and_memory",
        "title": "Trợ lý AI, Ẩn giá vốn và Quy tắc cửa hàng",
        "summary": "Cách bật/tắt Trợ lý AI, dùng chế độ Ẩn giá vốn an toàn và lưu Quy tắc cửa hàng để Trợ lý AI ghi nhớ thói quen nhập hàng.",
        "content": (
            "RetailPilot AI cung cấp kiểm soát minh bạch về quyền riêng tư và cá nhân hóa Trợ lý AI:\n"
            "1. Trợ lý AI & Ẩn giá vốn (/app/settings?section=ai): cửa hàng mới mặc định bật Trợ lý AI và tắt Ẩn giá vốn cho Chủ cửa hàng để trợ lý phân tích trọn vẹn số liệu bán hàng và giá nhập ngay từ câu hỏi đầu tiên. "
            "Nếu muốn riêng tư hơn, Chủ cửa hàng có thể bật công tắc Ẩn giá vốn bất cứ lúc nào (hoặc chuyển sang Chế độ cơ bản): mọi số tiền VNĐ, số điện thoại và email sẽ được tự động ẩn trước khi xử lý hội thoại, trong khi bảng tính chia vốn và thẻ số liệu hiển thị cho Chủ cửa hàng vẫn giữ chính xác 100%.\n"
            "2. Quy tắc cửa hàng: Chủ cửa hàng có thể lưu tối đa 30 quy tắc riêng (ví dụ 'Ưu tiên nhà cung cấp giao trong ngày', 'Không nhập quá 3 thùng mì mỗi tuần') ngay trong mục Cài đặt -> Trợ lý AI (/app/settings?section=ai#store-rules) hoặc nhờ Trợ lý AI (/app/assistant) đề xuất lưu. Các quy tắc đang bật sẽ tự động được áp dụng trong mọi cuộc trò chuyện của Chủ cửa hàng."
        ),
        "related_path": "/app/assistant",
        "keywords": (
            "tro ly ai thong minh",
            "che do co ban",
            "tro ly ai dam may",
            "ai dam may",
            "che gia von",
            "an gia von",
            "bao mat ai",
            "quy tac cua hang",
            "storememory",
            "store memory",
            "ghi nho cua hang",
            "quyen rieng tu",
        ),
    },
    {
        "id": "billing_and_quota",
        "title": "Gói dùng thử 14 ngày, hạn mức AI (100 / 1.000 lượt) và nâng cấp qua VietQR",
        "summary": "Thông tin thời gian dùng thử miễn phí, hạn mức lượt hỏi Trợ lý AI theo gói và cách thanh toán nâng cấp tự động qua VietQR.",
        "content": (
            "Chính sách gói sử dụng và hạn mức Trợ lý AI của RetailPilot AI:\n"
            "- Gói dùng thử miễn phí 14 ngày: mở đầy đủ tính năng đồng bộ KiotViet, dự báo nhu cầu, tối ưu chia vốn và 100 lượt hỏi Trợ lý AI trong suốt kỳ dùng thử.\n"
            "- Gói trả phí (theo tháng hoặc theo năm): nâng hạn mức lên 1.000 lượt hỏi Trợ lý AI mỗi tháng cùng toàn bộ tính năng vận hành chuyên sâu.\n"
            "- Lưu ý tính lượt: chỉ các câu hỏi hợp lệ được AI trả lời mới trừ 1 lượt; các thao tác phụ như bấm xác nhận/hủy thẻ hành động, quản lý lịch sử phiên chat, lưu Quy tắc cửa hàng, tìm @sản phẩm hay gửi đánh giá không trừ lượt.\n"
            "- Nâng cấp qua VietQR (/app/settings?section=billing): vào mục Cài đặt -> Gói cước & thanh toán, chọn gói tháng hoặc năm để tạo mã QR thanh toán VietQR kèm nội dung chuyển khoản tự động. Sau khi chuyển khoản đúng nội dung, hệ thống xác nhận và kích hoạt gói."
        ),
        "related_path": "/app/settings?section=billing",
        "keywords": (
            "dung thu 14 ngay",
            "goi dung thu",
            "trial",
            "han muc ai",
            "100 luot",
            "1000 luot",
            "1.000 luot",
            "nang cap goi",
            "goi tra phi",
            "thanh toan vietqr",
            "vietqr",
            "goi cuoc",
            "chuyen khoan",
        ),
    },
)


def _article_public_dict(article: dict[str, Any]) -> dict[str, str]:
    return {
        "id": str(article["id"]),
        "title": str(article["title"]),
        "summary": str(article["summary"]),
        "content": str(article["content"]),
        "related_path": str(article["related_path"]),
    }


def search_product_guide(query: str, limit: int = 3) -> dict[str, Any]:
    """Search RetailPilot AI & KiotViet Vietnamese guides using ASCII-folded keyword scoring."""
    raw_query = str(query or "")
    q_fold = _fold_vi(raw_query)
    if not q_fold:
        return {"query": raw_query, "match_count": 0, "articles": []}

    raw_tokens = [tok for tok in re.split(r"[^a-z0-9]+", q_fold) if len(tok) >= 2]
    tokens = [tok for tok in raw_tokens if tok not in _STOPWORDS] or raw_tokens
    if not tokens:
        return {"query": raw_query, "match_count": 0, "articles": []}

    # Unique tokens preserve signal without overweighting repeated words in long queries
    unique_tokens = list(dict.fromkeys(tokens))
    cap = max(1, min(int(limit or 3), len(KNOWLEDGE_ARTICLES)))

    scored: list[tuple[int, int, dict[str, Any]]] = []
    for idx, article in enumerate(KNOWLEDGE_ARTICLES):
        title_f = _fold_vi(article["title"])
        summary_f = _fold_vi(article["summary"])
        content_f = _fold_vi(article["content"])
        keywords_f = tuple(_fold_vi(kw) for kw in article.get("keywords", ()))
        keywords_joined = " ".join(keywords_f)

        score = 0
        if q_fold in title_f:
            score += 45
        elif q_fold in summary_f:
            score += 25

        for kw_f in keywords_f:
            if kw_f and kw_f in q_fold:
                # Longer phrase matches carry higher topical specificity
                score += 25 + min(15, len(kw_f.split()) * 4)

        token_hits = 0
        for tok in unique_tokens:
            matched_tok = False
            if re.search(rf"\b{re.escape(tok)}\b", title_f):
                score += 12
                matched_tok = True
            elif tok in title_f:
                score += 8
                matched_tok = True

            if re.search(rf"\b{re.escape(tok)}\b", keywords_joined):
                score += 10
                matched_tok = True
            elif tok in keywords_joined:
                score += 6
                matched_tok = True

            if re.search(rf"\b{re.escape(tok)}\b", summary_f):
                score += 5
                matched_tok = True

            if re.search(rf"\b{re.escape(tok)}\b", content_f):
                score += 2
                matched_tok = True

            if matched_tok:
                token_hits += 1

        if score > 0 and token_hits > 0:
            scored.append((score, -idx, article))

    scored.sort(key=lambda item: (-item[0], -item[1]))
    results = [_article_public_dict(item[2]) for item in scored[:cap]]
    return {
        "query": raw_query,
        "match_count": len(results),
        "articles": results,
    }
