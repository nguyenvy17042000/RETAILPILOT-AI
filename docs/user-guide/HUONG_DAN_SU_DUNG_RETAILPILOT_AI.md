# HƯỚNG DẪN SỬ DỤNG RETAILPILOT AI

**Trợ lý ra quyết định nhập hàng & tối ưu vốn cho tiệm tạp hóa, siêu thị mini kết nối KiotViet**

- **Địa chỉ truy cập:** https://retailpilot.tutorhub.id.vn
- **Thiết bị hỗ trợ:** Máy tính, máy tính bảng và điện thoại (dùng trực tiếp trên trình duyệt web Chrome/Safari, có thể lưu thành biểu tượng ngoài màn hình chính điện thoại)
- **Ngày cập nhật tài liệu:** 26/11/2026 *(đồng bộ toàn bộ giao diện 5 mục chính, Cài đặt 5 tab, Chế độ dữ liệu mẫu 7,5 tháng, Trợ lý AI và thanh toán VietQR theo đơn)*

---

## Mục lục

1. [Giới thiệu nhanh về RetailPilot AI](#1-gioi-thieu-nhanh-ve-retailpilot-ai)
2. [Đăng ký, Xác minh email & Dùng thử dữ liệu mẫu 7,5 tháng](#2-dang-ky-xac-minh-email--dung-thu-du-lieu-mau-75-thang)
3. [Kết nối KiotViet & Đồng bộ dữ liệu tự động](#3-ket-noi-kiotviet--dong-bo-du-lieu-tu-dong)
4. [Làm quen với giao diện (Máy tính & Điện thoại)](#4-lam-quen-voi-giao-dien-may-tinh--dien-thoai)
5. [Tổng quan — Tình hình tiệm, việc cần làm & dự báo doanh thu](#5-tong-quan--tinh-hinh-tiem-viec-can-lam--du-bao-doanh-thu)
6. [Nhập hàng — Chọn mức vốn, so sánh phương án & tạo phiếu KiotViet](#6-nhap-hang--chon-muc-von-so-sanh-phuong-an--tao-phieu-kiotviet)
7. [Hàng hóa — Tồn kho, hàng chờ nhập & tính giá xả hàng](#7-hang-hoa--ton-kho-hang-cho-nhap--tinh-gia-xa-hang)
8. [Trợ lý AI — Hỏi đáp số liệu thật, điều chuyển vốn & quy tắc cửa hàng](#8-tro-ly-ai--hoi-dap-so-lieu-that-dieu-chuyen-von--quy-tac-cua-hang)
9. [Cài đặt 5 mục, Bản tin sáng, Hỗ trợ & Thanh toán VietQR](#9-cai-dat-5-muc-ban-tin-sang-ho-tro--thanh-toan-vietqr)
10. [Thông báo, Trung tâm Trợ giúp & Câu hỏi thường gặp](#10-thong-bao-trung-tam-tro-giup--cau-hoi-thuong-gap)

---

## 1. Giới thiệu nhanh về RetailPilot AI

> **KiotViet giúp bạn quản lý việc bán hàng hằng ngày. RetailPilot AI giúp bạn quyết định nên nhập hàng gì, nhập bao nhiêu và chia đúng số vốn đang có sao cho hiệu quả nhất.**

RetailPilot AI tập trung giải quyết 3 câu hỏi quan trọng nhất mỗi tuần của chủ tiệm:
1. **Hôm nay tiệm sắp hết món nào?** — Nhắc sớm các mặt hàng bán chạy sắp đứt hàng (đã trừ sẵn số lượng hàng đang chờ về trên phiếu tạm KiotViet).
2. **Món nào đang tồn nhiều ôm vốn?** — Chỉ rõ những mặt hàng còn đủ bán trên 45 ngày để tạm ngừng nhập và chủ động tính giá xả hàng thu hồi tiền mặt.
3. **Với đúng số tiền đang có (ví dụ 4 triệu, 6 triệu hay 10 triệu), nên nhập món nào và bao nhiêu?** — Tự động phân bổ vốn theo đúng **quy cách thùng/lốc**, **số lượng đặt tối thiểu** và chặn ngay những mặt hàng có giá nhập cao hơn hoặc bằng giá bán.

> **An toàn tuyệt đối cho dữ liệu KiotViet:** RetailPilot AI **không bao giờ** tự ý sửa giá bán, xóa hàng hay tự hoàn tất nhập kho trên KiotViet. Hệ thống chỉ tạo **Phiếu nhập tạm (`PNxxxxxx`)** sau khi chính chủ cửa hàng kiểm tra và bấm xác nhận.

---

## 2. Đăng ký, Xác minh email & Dùng thử dữ liệu mẫu 7,5 tháng

### Bước 1: Tạo tài khoản
1. Truy cập https://retailpilot.tutorhub.id.vn và bấm **Dùng thử miễn phí 14 ngày** (hoặc **Đăng ký**).
2. Điền 3 thông tin đơn giản:
   - **Họ và tên chủ tiệm**
   - **Email đăng nhập** *(dùng để nhận mã xác minh và khôi phục mật khẩu khi cần)*
   - **Mật khẩu** *(tối thiểu 8 ký tự)*
3. Bấm **Tạo tài khoản**.

### Bước 2: Xác minh email bằng mã 6 chữ số
Ngay sau khi đăng ký, hệ thống gửi mã xác minh gồm 6 chữ số về hộp thư email của bạn. Hãy nhập mã này tại màn hình **Xác minh email** (`/verify-email`) để kích hoạt tài khoản an toàn.

### Bước 3: Chọn 1 trong 2 cách bắt đầu
Tại màn hình **Kết nối KiotViet** (`/app/connect`), bạn có thể chọn ngay:
- **Cách 1 — Xem thử dữ liệu mẫu ngay (khuyên dùng nếu muốn trải nghiệm trước):** Nạp sẵn dữ liệu mẫu cửa hàng tạp hóa trong **7,5 tháng** để dùng thử toàn bộ màn hình Tổng quan, Nhập hàng, Hàng hóa và Trợ lý AI ngay lập tức. **Thời gian dùng thử miễn phí 14 ngày chưa bị trừ** khi đang xem dữ liệu mẫu; khi thoát chế độ mẫu, toàn bộ đơn nháp/đơn mẫu được dọn sạch tự động.
- **Cách 2 — Kết nối gian hàng KiotViet thật:** Bắt đầu **14 ngày dùng thử miễn phí** với đầy đủ tính năng và **100 lượt hỏi Trợ lý AI**, **không cần nhập thẻ thanh toán** và **không tự động thu phí** khi hết hạn.

---

## 3. Kết nối KiotViet & Đồng bộ dữ liệu tự động

### 3.1. Cách lấy 3 thông tin kết nối trên KiotViet (chỉ làm 1 lần)
Bạn có thể bấm nút **Mở hướng dẫn 4 bước có hình minh họa** ngay trên màn hình kết nối:
1. Đăng nhập trang quản lý KiotViet trên máy tính bằng tài khoản chủ gian hàng → chọn **Thiết lập** (biểu tượng bánh răng) → **Thiết lập cửa hàng**.
2. Chọn **Thiết lập kết nối API** ở menu bên trái *(nếu chưa thấy mục này, hãy nhắn nhân viên hỗ trợ KiotViet bật giúp)*.
3. Sao chép **Client ID** và **Mã bảo mật** *(chỉ bấm Tạo mã bảo mật nếu ô đang trống; không bấm tạo lại nếu cửa hàng đang nối KiotViet với phần mềm khác)*.
4. Nhập vào RetailPilot AI:
   - **Tên gian hàng:** phần chữ đứng trước `.kiotviet.vn` *(ví dụ `taphoacoba.kiotviet.vn` → nhập `taphoacoba`)*.
   - **Client ID** và **Mã bảo mật** vừa sao chép *(lưu ý: Client ID là chuỗi mã trong mục Thiết lập kết nối API, không nhập email đăng nhập vào ô này)*.

### 3.2. Quy trình kết nối 3 bước
1. **Bước 1 — Kiểm tra kết nối:** Dán đủ 3 thông tin trên và bấm **Kiểm tra & tải chi nhánh**.
2. **Bước 2 — Chọn 1 chi nhánh:** Chọn đích danh chi nhánh bạn đang quản lý (giúp số liệu tồn kho không bị cộng lẫn giữa nhiều chi nhánh) và chọn khung giờ đồng bộ ban đêm.
3. **Bước 3 — Đồng bộ dữ liệu:** Theo dõi thanh tiến trình khi hệ thống kéo tồn kho, danh sách nhà cung cấp, hàng đang chờ nhập và lịch sử hóa đơn 12 tháng gần nhất.

### 3.3. Đồng bộ nhanh, tự động ban đêm & kiểm tra thiếu giá vốn
- **Đồng bộ nhanh 1 chạm:** Khi đã kết nối gian hàng thật, bấm nút đồng bộ KiotViet ngay thanh trên cùng để cập nhật tồn kho, phiếu nhập tạm và hóa đơn mới nhất *(nút này được ẩn gọn khi bạn đang xem dữ liệu mẫu)*.
- **Đồng bộ tự động mỗi đêm:** Hệ thống tự cập nhật theo giờ Việt Nam bạn đã chọn trong **Cài đặt → Kết nối KiotViet**.
- **Xem mặt hàng thiếu giá vốn:** Báo cáo chất lượng dữ liệu nằm ngay bên dưới phần kết nối trong **Cài đặt → Kết nối KiotViet**. Tại đây bạn xem được tỷ trọng doanh thu đang được phân tích và danh sách các mặt hàng chưa có giá vốn để bổ sung trên KiotViet rồi đồng bộ lại.

---

## 4. Làm quen với giao diện (Máy tính & Điện thoại)

Giao diện RetailPilot AI được thiết kế gọn nhẹ, nhất quán trên cả màn hình máy tính lẫn điện thoại:

| Vị trí | Mục | Công dụng chính |
| --- | --- | --- |
| Thanh chính (và đáy Mobile) | **Tổng quan** | Nắm tình hình cửa hàng trong 10 giây: *Việc cần làm hôm nay*, top 4 mặt hàng cần nhập gấp, doanh thu dự báo và biến động vốn tồn nhiều |
| Thanh chính (và đáy Mobile) | **Nhập hàng** | Chọn mức vốn, rà số lượng, so sánh các mức vốn, chốt đơn `PO-xxxxx`, đẩy phiếu tạm KiotViet và theo dõi **Lịch sử đơn nhập** |
| Thanh chính (và đáy Mobile) | **Hàng hóa** | Theo dõi tồn kho, hàng đang về (`+X`), dự báo bán từng mặt hàng và dùng công cụ **Tính giá xả hàng** |
| Thanh chính (và đáy Mobile) | **Trợ lý AI** | Hỏi đáp số liệu kho thật, điều chuyển vốn, mô phỏng ngân sách và thực hiện thao tác có xác nhận 2 bước |
| Góc trên phải *(và tab thứ 5 đáy Mobile)* | **Cài đặt** | Gồm **5 mục gọn gàng**: Kết nối KiotViet, Cửa hàng & bản tin, Trợ lý AI, Tài khoản & bảo mật, Gói cước & hỗ trợ |
| Thanh trên cùng | **Chuông Thông báo & Trợ giúp** | Nhận cảnh báo hàng sắp hết (dưới 2 ngày bán), trạng thái đồng bộ, thanh toán và mở nhanh **Trung tâm Trợ giúp** (`/help`) |

---

## 5. Tổng quan — Tình hình tiệm, việc cần làm & dự báo doanh thu

Màn hình **Tổng quan** (`/app`) giúp chủ tiệm nhìn ra ngay việc quan trọng nhất trong ngày:
- **Khung ngày (`7 ngày` / `14 ngày` / `30 ngày`):** Chuyển đổi nhanh toàn bộ dự báo và gợi ý nhập hàng theo đúng chu kỳ đi hàng của tiệm.
- **Việc cần làm hôm nay & Top 4 mặt hàng khẩn cấp:** Liệt kê tối đa 4 mặt hàng có nguy cơ đứt hàng cao nhất kèm số ngày đủ bán còn lại và nút **Lên đơn nhập ngay →**.
- **3 chỉ số cốt lõi:** *Doanh thu dự báo*, *Mặt hàng sắp hết* (dưới 5 ngày bán), và *Vốn nằm trong hàng tồn nhiều* (trên 45 ngày bán).
- **Biểu đồ So sánh doanh thu:** Đối chiếu **TB toàn kỳ**, **TB 3 tháng** và **Dự báo** theo cùng khung ngày *(bấm xem giải thích cách tính khi cần)*.
- **Thẻ Biến động vốn tồn nhiều:** Theo dõi mức giảm/tăng vốn đọng qua 30 ngày (có thể bấm mở xem phân tích chi tiết).
- **Thanh nhắc gọn cho cửa hàng mới (`Bước tiếp theo · X/4`) & Cảnh báo trạng thái:** Hướng dẫn 4 bước khởi đầu; nhắc nhẹ khi dữ liệu đồng bộ quá 24 giờ; khi hết hạn dùng thử sẽ hiển thị nhãn **Hết hạn** rõ ràng cùng nút **Gia hạn để lên đơn nhập**.

---

## 6. Nhập hàng — Chọn mức vốn, so sánh phương án & tạo phiếu KiotViet

Màn hình **Nhập hàng** (`/app/orders`) gồm 2 tab rõ ràng: **Lập đơn mới** và **Lịch sử đơn nhập**.

### Tab 1: Lập đơn mới
1. **Thanh chọn ngân sách 1 hàng gọn nhẹ:**
   - Chọn nhanh giữa 3 mức gợi ý: **`Tiết kiệm`**, **`Cân bằng`** hoặc **`Mở rộng`**, hoặc gõ trực tiếp **số vốn khác** ngay cạnh đó rồi bấm **Áp dụng**.
   - Bấm **`So sánh các mức vốn`** để mở bảng đối chiếu giữa số tiền bỏ ra, số mặt hàng được bảo vệ khỏi thiếu hàng và lãi gộp dự kiến — có thể bấm chọn áp dụng ngay trong cửa sổ đó.
   - Phần **Mức dự phòng sức bán** hiện tại hiển thị gọn ngay đầu mục vốn *(muốn đổi mặc định, bấm thẳng vào nhãn để sang **Cài đặt → Cửa hàng & bản tin**)*.
2. **Rà soát & điều chỉnh từng mặt hàng:**
   - Bấm **`-`** / **`+`** hoặc gõ trực tiếp số lượng cần nhập.
   - Bấm **`Bỏ chọn`** để đặt số lượng một mặt hàng về `0` ngay *(hệ thống hiện thông báo kèm nút **Hoàn tác** trong vài giây nếu bạn bấm nhầm)*.
   - Bấm vào tên bất kỳ mặt hàng nào để mở **ngăn chi tiết**: xem *Hàng đang chờ nhập*, điều chỉnh trực tiếp số lượng, hoặc cập nhật **quy cách thùng/lốc** và **số lượng đặt tối thiểu** cho lần sau.
3. **Kiểm tra trước khi chốt:**
   - Thanh tổng kết bám dưới màn hình luôn hiển thị **Tổng tiền nhập**, **Ngân sách còn lại** và nút **Xem đơn theo nhà cung cấp** (trên điện thoại hiển thị gọn một dòng để không che danh sách hàng).
   - Có thể bấm **Tải nháp Excel** hoặc **Tải nháp PDF** (có đóng dấu bản nháp chưa chốt) để rà lại trước khi lưu chính thức.

### Chốt đơn & Tab 2: Lịch sử đơn nhập
1. Bấm **Chốt & lưu đơn nhập** để tạo mã đơn cố định (`PO-xxxxx`).
2. Trong **Lịch sử đơn nhập**, đơn vừa lưu luôn hiển thị trạng thái rõ ràng để không bị nhầm lẫn:
   - **`Đã chốt · Chưa tạo phiếu KiotViet`** *(khi bạn mới lưu đơn trên RetailPilot AI, chưa gửi sang KiotViet)*.
   - **`Đã tạo phiếu KiotViet`** kèm mã phiếu tạm **`PNxxxxxx`** *(sau khi bạn bấm Tạo phiếu KiotViet)*.
3. Các thao tác sẵn có cho từng nhà cung cấp:
   - **Tạo phiếu KiotViet:** Đẩy phiếu nhập tạm `PNxxxxxx` sang KiotViet theo đúng từng nhà cung cấp (hệ thống chặn đẩy trùng nếu phiếu tạm còn hiệu lực).
   - **Đối soát KiotViet:** Kiểm tra lại với KiotViet; nếu phiếu tạm đó đã được hoàn tất nhập kho hoặc **đã bị hủy bên KiotViet**, trạng thái trên RetailPilot AI sẽ tự động cập nhật tương ứng.
   - **Đánh dấu đã nhận hàng:** Dùng khi bạn nhập kho thủ công mà không qua nút đẩy phiếu.
   - **Tải Excel / tệp nén Excel KiotViet**, **Tải PDF phiếu nhập** hoặc **Sao chép tin nhắn Zalo** gửi cho từng nhà cung cấp.
   - **Xóa đơn chốt nhầm:** Với những đơn chưa tạo phiếu trên KiotViet và chưa xác nhận nhận hàng, bạn có thể bấm **Xóa đơn** để giữ lịch sử gọn sạch.

---

## 7. Hàng hóa — Tồn kho, hàng chờ nhập & tính giá xả hàng

Màn hình **Hàng hóa** (`/app/products`) gom toàn bộ tồn kho, hàng đang về (`+X`) và tốc độ bán trên một bảng dễ tra cứu:
- **5 bộ lọc đồng nhất:** *Tất cả*, *Sắp hết* (dưới 5 ngày bán), *Tồn nhiều* (trên 45 ngày bán), *Đang có hàng về*, và *Thiếu giá vốn*.
- **Tìm kiếm nhanh & lọc theo nhà cung cấp**; nổi bật nhóm mặt hàng đang ôm vốn nhiều nhất.
- **Ngăn chi tiết sản phẩm & Công cụ `Tính giá xả hàng`:** Khi bấm vào một mặt hàng, ngoài việc xem tồn kho thực tế, hàng chờ về và nhu cầu dự báo, nếu mặt hàng đang tồn nhiều bạn có thể bật **`Tính giá xả hàng`** để thử các mức giảm giá khác nhau, thấy ngay **tiền lãi còn lại trên từng đơn vị**, **tiền vốn thu hồi được** và **mức giá hòa vốn** trước khi quyết định khuyến mãi. Từ đây bạn cũng có thể bấm thẳng sang **Hỏi Trợ lý AI** hoặc **Mở màn hình Nhập hàng**.

---

## 8. Trợ lý AI — Hỏi đáp số liệu thật, điều chuyển vốn & quy tắc cửa hàng

Bấm **Trợ lý AI** (`/app/assistant`) để trò chuyện bằng tiếng Việt tự nhiên với dữ liệu thật của chính cửa hàng bạn:

### 8.1. Trợ lý AI có thể giúp gì?
- **Tra cứu hàng sắp hết & hàng tồn nhiều ôm vốn:** *"Mặt hàng nào sắp hết nhưng chưa có hàng về?"*, *"Món nào đang ôm vốn nhiều nhất?"* — hệ thống luôn đối chiếu trực tiếp dữ liệu kho hiện tại từ KiotViet để trả lời đúng tên hàng và số lượng thật.
- **Mô phỏng chia vốn & điều chuyển ngân sách:** *"Nếu tuần này chỉ có 4 triệu thì nhập gì?"*, *"Tôi muốn bớt mặt hàng X để chuyển vốn nhập thêm mặt hàng Y được không?"* — nếu mặt hàng bạn hỏi không có trong danh mục KiotViet của tiệm, Trợ lý sẽ nói rõ và gợi ý đúng những mặt hàng sắp hết đang cần vốn nhất, kèm nút mở thẳng sang bản nháp đơn nhập.
- **Dự báo theo tuần / tháng:** Hỏi nhu cầu bán trong 7, 14 hoặc 30 ngày tới cho từng mặt hàng hoặc toàn cửa hàng.
- **Thao tác an toàn có xác nhận 2 bước:** Khi bạn yêu cầu *"Chốt đơn nhập..."*, *"Cập nhật giá nhập..."* hoặc *"Đồng bộ lại KiotViet"*, Trợ lý AI luôn hiện **thẻ xem trước** để chính bạn bấm **Xác nhận thực hiện** hoặc **Hủy** trước khi hệ thống lưu bất kỳ thay đổi nào.

### 8.2. Mẹo sử dụng hiệu quả
- Gõ **`@`** để chọn đích danh **Sản phẩm** hoặc **Nhà cung cấp** khi tiệm có nhiều mã tên gần giống nhau.
- Thanh bên trái cho phép tìm kiếm, **Ghim**, **Đổi tên** hoặc **Xóa** các đoạn hội thoại cũ.
- Bấm **Quy tắc cửa hàng** *(dành cho Chủ cửa hàng)* để lưu tối đa 30 lưu ý riêng *(ví dụ: "Ưu tiên nhà cung cấp Minh Phát", "Không nhập quá 5 thùng nước ngọt mỗi tuần")*.
- Dùng nút **`Ẩn giá vốn`** ngay trên thanh công cụ nếu muốn che toàn bộ giá nhập, lợi nhuận và số tiền nhạy cảm khi dùng chế độ thông minh.

---

## 9. Cài đặt 5 mục, Bản tin sáng, Hỗ trợ & Thanh toán VietQR

Bấm vào **Cài đặt** (`/app/settings`) để quản lý tập trung toàn bộ thiết lập cửa hàng trong **5 mục gọn gàng**:

1. **Kết nối KiotViet:** Cập nhật thông tin kết nối 3 bước, chọn giờ đồng bộ tự động mỗi đêm, chạy đồng bộ nhanh / đồng bộ lại 12 tháng, xem **Báo cáo chất lượng dữ liệu** (mặt hàng thiếu giá vốn) và lịch sử đồng bộ gần đây.
2. **Cửa hàng & bản tin:** Chỉnh tên cửa hàng, loại hình kinh doanh, ngân sách & khung ngày mặc định, chọn **Mức dự phòng sức bán mặc định** (`An toàn`, `Cân bằng` hoặc `Mở rộng`), và cài đặt **Bản tin nhập hàng buổi sáng** *(tự gửi email tóm tắt mỗi sáng khi có mặt hàng sắp hết; bạn có thể bật/tắt, chọn khung giờ `06:00–09:00`, bấm **Xem thử mẫu bản tin buổi sáng** hoặc **Gửi thử bản tin về email**)*.
3. **Trợ lý AI:** Chọn giữa **`Chế độ cơ bản`** *(trả lời nhanh theo mẫu phân tích sẵn có trong phần mềm)* và **`Trợ lý AI thông minh`**, bật/tắt **`Ẩn giá vốn`**, quản lý **Quy tắc cửa hàng** và xem tóm tắt lượt hỏi đã dùng (kèm nút mở nhật ký chi tiết).
4. **Tài khoản & bảo mật:** Sửa tên, email, đổi mật khẩu, kiểm tra & đăng xuất các thiết bị đang đăng nhập, và mở vùng **Xóa tài khoản và toàn bộ dữ liệu cửa hàng** khi muốn ngừng sử dụng hoàn toàn.
5. **Gói cước & hỗ trợ:** Xem gói dịch vụ hiện tại, quản lý đơn thanh toán đang mở *(có nút **Hủy đơn** ngay trên banner nếu chưa muốn thanh toán)*, xem lịch sử giao dịch, tải tệp biên nhận PDF, gửi yêu cầu hoàn tiền trong 14 ngày, và gửi/theo dõi **Yêu cầu hỗ trợ** trực tiếp tới đội ngũ chăm sóc khách hàng.

### Bảng giá dịch vụ & Cách thanh toán VietQR
| Gói sử dụng | Chi phí | Hạn mức Trợ lý AI | Quyền lợi chính |
| --- | --- | --- | --- |
| **Dùng thử 14 ngày** | **Miễn phí** | **100 lượt** / kỳ dùng thử | Đầy đủ tính năng cho 1 chi nhánh KiotViet |
| **Gói tháng** | **199.000đ / tháng** | **1.000 lượt / tháng** | Tự động đồng bộ KiotViet mỗi đêm, tối ưu đơn nhập & toàn bộ Trợ lý AI |
| **Gói năm** *(Tiết kiệm ~17%)* | **1.990.000đ / năm** | **1.000 lượt / tháng** | Trọn quyền lợi 365 ngày; nếu đang dùng Gói tháng nâng cấp lên sẽ giữ nguyên số ngày còn lại và cộng dồn thêm 365 ngày |

- **Quy trình nâng cấp tại `/app/checkout`:**
  1. Chọn **Gói tháng** hoặc **Gói năm** → bấm **Tạo mã thanh toán VietQR** *(mã có hiệu lực 30 phút; việc bấm chuyển qua lại xem giá giữa các gói không tự sinh đơn thừa)*.
  2. Mở **ứng dụng ngân hàng bất kỳ (VietQR)** để quét mã QR, hoặc bấm **Chép** đầy đủ số tài khoản, số tiền và nội dung chuyển khoản dạng `RP ...`.
  3. Hệ thống tự động kiểm tra giao dịch mỗi **5 giây** và kích hoạt gói ngay khi nhận đủ tiền, sau đó chuyển sang trang kết quả (`/app/payment/result`) để tải **tệp biên nhận PDF**. Nếu vừa chuyển khoản xong mà chưa kịp cập nhật, bạn có thể bấm **Tôi đã chuyển khoản** hoặc bấm **Hủy đơn & chọn gói khác** nếu đổi ý.
  4. **Hoàn tiền minh bạch 14 ngày:** Chi tiết điều kiện và quy trình hoàn tiền xem tại `/refund-policy`.

---

## 10. Thông báo, Trung tâm Trợ giúp & Câu hỏi thường gặp

- **Chuông Thông báo:** Tự động nhắc khi vừa đồng bộ phát hiện mặt hàng sắp hết (dưới 2 ngày bán), khi đồng bộ đêm gặp sự cố kết nối KiotViet, hoặc khi có cập nhật về thanh toán/hỗ trợ.
- **Trung tâm Trợ giúp (`/help`) & Chính sách:** Nơi tra cứu nhanh cách lấy mã kết nối KiotViet, giải đáp các thắc mắc phổ biến và xem các điều khoản sử dụng (`/terms`), quyền riêng tư minh bạch AI (`/privacy`) và chính sách hoàn tiền (`/refund-policy`).

### Câu hỏi thường gặp
**1. Bấm "Chốt & lưu đơn nhập" có tự tạo phiếu bên KiotViet không?**
Không. Bấm chốt chỉ lưu thành đơn `PO-xxxxx` trong **Lịch sử đơn nhập** trên RetailPilot AI với nhãn *Đã chốt · Chưa tạo phiếu KiotViet*. Phiếu tạm bên KiotViet chỉ được tạo khi chính bạn bấm **Tạo phiếu KiotViet** (hoặc khi bạn chủ động tải tệp Excel về nhập tay). Nếu chốt nhầm mà chưa tạo phiếu KiotViet, bạn có thể bấm **Xóa đơn** ngay trong Lịch sử.

**2. Vì sao một số mặt hàng trên KiotViet không thấy trong gợi ý nhập hàng?**
Thường do 1 trong 3 lý do: (1) mặt hàng chưa có **giá vốn** trên KiotViet, (2) mặt hàng có **giá nhập lớn hơn hoặc bằng giá bán** nên hệ thống tự khóa để tránh lỗ, hoặc (3) chưa có hóa đơn bán hàng phát sinh. Vào **Cài đặt → Kết nối KiotViet** để xem ngay danh sách mặt hàng cần bổ sung giá vốn.

**3. Tôi muốn xem thử trước khi kết nối KiotViet thật có mất 14 ngày dùng thử không?**
Không. Tại bước kết nối ban đầu, bạn có thể bấm **Xem thử dữ liệu mẫu ngay** để trải nghiệm bộ dữ liệu 7,5 tháng sẵn có mà không tốn ngày dùng thử. Kỳ dùng thử 14 ngày chỉ tính khi bạn bắt đầu kết nối với gian hàng KiotViet thật (hoặc chọn thoát chế độ mẫu).

**4. Quên mật khẩu đăng nhập thì lấy lại bằng cách nào?**
Tại màn hình **Đăng nhập**, bấm **Quên mật khẩu?**, nhập email đã đăng ký để nhận mã xác nhận 6 chữ số gửi về hộp thư (hiệu lực 15 phút) và đặt mật khẩu mới.

**5. Dùng trên điện thoại tại quầy bán hàng có thuận tiện không?**
Có. Toàn bộ 5 mục chính (**Tổng quan, Nhập hàng, Hàng hóa, Trợ lý AI, Cài đặt**) đều nằm gọn ở thanh điều hướng đáy trên điện thoại, hiển thị vừa vặn không tràn màn hình để bạn kiểm hàng, rà đơn hoặc hủy/thanh toán gói nhanh ngay tại quầy.

---

### Quy trình 5 phút mỗi tuần cho chủ tiệm
1. **Mở Tổng quan:** Xem nhanh top mặt hàng khẩn cấp, bản tin sáng và bấm đồng bộ KiotViet nếu vừa nhập kho.
2. **Vào Nhập hàng (hoặc hỏi Trợ lý AI):** Chọn mức vốn phù hợp hoặc mở *So sánh các mức vốn*, rà lại số lượng và dùng nút *Bỏ chọn* cho những món chưa cần lấy.
3. **Chốt đơn & gửi nhà cung cấp:** Bấm *Chốt & lưu đơn nhập*, sao chép tin nhắn Zalo gửi nhà cung cấp và bấm *Tạo phiếu KiotViet* (hoặc xuất tệp Excel) để sẵn sàng đối soát khi xe hàng giao tới.
