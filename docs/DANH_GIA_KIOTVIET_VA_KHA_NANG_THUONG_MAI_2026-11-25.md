# RetailPilot AI — Kiểm chứng bằng gian hàng KiotViet và đánh giá khả năng thương mại

**Ngày kiểm tra 25/11/2026 · Phạm vi một gian hàng, một chi nhánh · Báo cáo dành cho chủ dự án**

## 1. Quyết định

| Mục đích | Đánh giá | Căn cứ |
|---|---|---|
| Nộp sản phẩm, báo cáo đồ án hoặc dự thi | **Đủ** | Tài khoản mới đi từ kết nối POS thật đến dự báo, phân bổ vốn, lập đơn, xuất phiếu và xem lại lịch sử. Có thể trình diễn và đối chiếu số liệu. |
| Chào bán thử cho cửa hàng độc lập dùng KiotViet | **Có thể mời pilot có người hỗ trợ** | Chủ tiệm nhận được phương án mua cụ thể trong ngân sách. Trước khi thu tiền cần thống nhất phạm vi dữ liệu, đơn vị mua, quy trình duyệt, hỗ trợ và cách xử lý sự cố. |
| Bán rộng rãi như dịch vụ doanh nghiệp có cam kết vận hành | **Chưa đủ bằng chứng nghiệm thu** | Còn lỗi kiểm thử, các giả định nghiệp vụ cần xác nhận, thiếu minh chứng khôi phục sau sự cố và vận hành nhiều cửa hàng đồng thời. Hiệu quả kinh doanh cần đo qua các chu kỳ nhập hàng thật. |

## 2. Đã kiểm tra ở đâu và bằng cách nào

Mình dùng Edge mở bản web đã build, đăng ký tài khoản RetailPilot mới trên máy cục bộ và nhập thông tin KiotViet qua màn hình kết nối của sản phẩm. Backend gọi KiotViet thật. Cơ sở dữ liệu RetailPilot, tài khoản, bản chụp dữ liệu và đơn đã chốt của phiên kiểm tra nằm trong thư mục tạm. Trên gian hàng nguồn chỉ phát sinh xác thực và đọc dữ liệu. Thông tin xác thực và danh sách sản phẩm chi tiết được loại khỏi báo cáo.

Trang chủ công khai tham chiếu cùng tên tệp JavaScript với bản vừa build và endpoint kiểm tra sức khỏe trả HTTP 200. Hai phép kiểm tra này xác nhận khả năng truy cập tại thời điểm thử. Kiểm tra toàn luồng dùng bản cục bộ, không đo thời gian hoạt động dài hạn của máy chủ công khai.

API bảng giá công khai trả về dùng thử 14 ngày, gói tháng **199.000 đồng** và gói năm **1.990.000 đồng**. Đây là giá niêm yết tại thời điểm kiểm tra. Báo cáo chưa xác minh doanh thu đã thu hoặc tỷ lệ gia hạn của khách hàng.

## 3. Luồng chủ cửa hàng và kết quả quan sát

| Bước | Kết quả |
|---|---|
| Đăng ký → kết nối | Mở được màn hình nhập tên gian hàng, Client ID, mã bảo mật. KiotViet xác thực thành công và trả **1 chi nhánh, 5 nhà cung cấp, 38 mã hàng**. Luồng onboarding yêu cầu kết nối thật. Backend vẫn có API tải tệp dành cho chủ cửa hàng. |
| Chọn chi nhánh → đồng bộ | Lần đầu lấy lịch sử trong cửa sổ tối đa 12 tháng. Có **8 tháng đầy đủ** để phân tích. Chạy lại chuyển sang đồng bộ tăng dần **14 ngày**, vẫn thu được 18 mã đủ điều kiện. |
| Tổng quan → hàng hóa | Trong 18 mã được phân tích có **9 mã sắp hết, 5 mã tồn nhiều, 4 mã còn ổn** theo quy tắc của ứng dụng. Có 6 mã có hàng đang về, số này có thể trùng với ba nhóm trên. |
| Đối chiếu với POS | Đọc lại danh mục qua KiotViet Public API, ghép mã hàng và chi nhánh. **18/18** khớp tồn khả dụng theo công thức của ứng dụng và **18/18** khớp giá vốn chi nhánh. Kết quả này chưa đối soát toàn bộ doanh thu hóa đơn, chiết khấu hoặc hàng trả. |
| Dự báo → chọn vốn → rà đơn | Chạy được cả 7, 14, 30 ngày. Thử hai ngân sách tùy chỉnh có số mặt hàng và tổng mua khác nhau. Cả năm phương án đều nằm trong ngân sách. |
| Tách phiếu → chốt đơn | Trình duyệt tải được bản nháp Excel và PDF. Đã kiểm tra cấu trúc tệp ZIP/Excel và dấu nhận diện PDF. Bấm **Chốt & lưu đơn nhập** trả HTTP 201, lịch sử có một đơn ở trạng thái đã chốt. Đọc lại bản PDF, tệp nhập KiotViet và nội dung để sao chép sang Zalo đều trả HTTP 200. |
| Trợ lý và cài đặt | Mở được hai trang. Một câu hỏi về tồn kho trả HTTP 200 ở môi trường cục bộ không cấu hình dịch vụ AI bên ngoài. Chất lượng câu trả lời, streaming qua Cloud và các thao tác có xác nhận cần bộ nghiệm thu riêng. |
| Di động và quyền truy cập | Ở chiều rộng 390 px, bốn trang Tổng quan, Hàng hóa, Nhập hàng và Trợ lý không tràn ngang toàn trang. Một phiên chưa đăng nhập đọc tồn kho nhận HTTP 401. Phép thử này chưa bao phủ mọi thao tác di động hoặc mọi tổ hợp phân quyền. |

**Phạm vi dữ liệu là điểm cần nói rõ nhất khi bán.** 18/38 mã, tương đương **47,4% danh mục**, đủ điều kiện phân tích. Hệ thống báo 20 mã thiếu giá vốn. Đây là tỷ lệ theo số mã. Muốn biết phần kinh doanh thực sự được bao phủ, cần đối soát tỷ trọng doanh thu và lượng bán của các mã này với POS. Khi tư vấn khách, nên cho thấy nguyên nhân loại từng mã, cách bổ sung giá vốn và kết quả sau khi đồng bộ lại.

## 4. Đơn nhập mà hệ thống thực sự đề xuất

Số tiền là VND. Ba dòng đầu dùng lựa chọn “Cân bằng” của từng kỳ. Hai dòng cuối giữ cùng kỳ 7 ngày và đổi riêng ngân sách.

| Kỳ | Ngân sách | Tổng đề xuất mua | Còn lại | Mặt hàng |
|---|---:|---:|---:|---:|
| 7 ngày | 6.784.000 | 6.754.500 | 29.500 | 6 |
| 14 ngày | 25.936.000 | 25.935.500 | 500 | 8 |
| 30 ngày | 85.702.000 | 85.702.000 | 0 | 12 |
| 7 ngày, tùy chỉnh | 3.000.000 | 2.994.500 | 5.500 | 5 |
| 7 ngày, tùy chỉnh | 6.000.000 | 5.996.500 | 3.500 | 6 |

Hai phương án tùy chỉnh đều chia được cho hai nhà cung cấp. Đây là minh chứng phù hợp nhất cho lợi ích hiện tại của sản phẩm. Khi chủ tiệm đổi vốn, họ thấy ngay danh mục và số tiền cần mua. Lãi gộp dự kiến vẫn phụ thuộc sức bán, giá nhập thực trả, quy cách mua và việc hàng về đúng hạn.

## 5. Hiệu quả AI trên chính dữ liệu đồng bộ

Mình chạy lại bằng lõi dự báo của dự án trên dữ liệu bán hàng lấy từ POS. Phương pháp được chọn bằng dữ liệu tháng 7–9/2026, sau đó đánh giá trên tháng 10/2026 với 18 mã đủ điều kiện. WAPE là tổng sai số tuyệt đối chia cho tổng lượng bán thực tế. Giá trị thấp hơn là tốt hơn.

| Phương pháp | WAPE tháng 10 |
|---|---:|
| Bình quân 3 tháng | **4,90%** |
| Bình quân lịch sử tích lũy | 5,21% |
| Phương án kết hợp, chọn phương pháp theo mã | 5,43% |
| Phương án học máy được chọn | 8,32% |

Phương án kết hợp giảm sai số so với dùng riêng mô hình học máy. Ở kỳ này, bình quân 3 tháng vẫn tốt hơn phương án kết hợp **0,53 điểm phần trăm**. Với dự báo hiện tại, API báo **2 mã dùng học máy, 16 mã dùng phương pháp cơ sở**. Qua 36 quan sát được dùng đánh giá khoảng dự báo, khoảng thấp–cao bao được giá trị thực tế **27,8%**. Khi trình bày, nên gọi đây là các kịch bản nhu cầu và ghi rõ độ bao phủ quan sát được.

Đây là kiểm định theo **tháng** trên một gian hàng. Luồng lập kế hoạch quy đổi nhu cầu tháng theo số ngày của kỳ. Muốn quảng bá độ chính xác theo tuần cần đo riêng sai số 7/14/30 ngày trên nhiều thời điểm, nhiều cửa hàng và so sánh với cách đặt hàng hiện tại. Số liệu ở đây cũng chưa chứng minh cửa hàng giảm tồn kho hay tăng lãi sau khi dùng sản phẩm.

## 6. Những điểm ảnh hưởng trực tiếp đến khách trả tiền

| Ưu tiên | Phát hiện | Điều kiện nghiệm thu đề xuất |
|---|---|---|
| Trước khi nộp | Trang đơn nhập tính phần trăm **đã sử dụng** nhưng gắn vào nhãn “Ngân sách còn lại”. Dễ thấy nhất ở phương án dùng hết vốn. | Tiền còn 0 đồng hiển thị còn 0%, và các trường hợp còn một phần ngân sách cũng khớp tiền với phần trăm. |
| Trước pilot | Luồng đồng bộ tạo điều kiện mua mặc định với quy cách 1, số lượng tối thiểu 1 và thời gian giao 2 ngày. Ngày hàng đang về cũng có thể được suy ra bằng hôm nay cộng 2 ngày. | Phân biệt dữ liệu POS, giả định hệ thống và thông tin chủ tiệm đã xác nhận. Kiểm tra vài mã bán lẻ nhưng nhập theo thùng, có MOQ và lịch giao khác nhau. |
| Trước pilot | Tạo phiếu tạm lên KiotViet và đối soát có mã nguồn cùng các bài test, nhưng quyền ghi và toàn bộ vòng đời phiếu thật chưa được nghiệm thu trong lần này. | Dùng gian hàng được phép tạo chứng từ để thử tạo một phiếu, gửi lại, xử lý mất kết nối, hủy hoặc nhận hàng rồi đối soát số phiếu và số lượng. |
| Trước pilot | Có giao diện gói cước, VietQR, quản trị, email và phân quyền. Phép thử hiện tại chưa nghiệm thu giao dịch thanh toán, thư OTP thực nhận hoặc hóa đơn cho khách doanh nghiệp. | Đo trọn luồng hết hạn → thanh toán → mở đúng gói → ghi nhận một lần, kể cả thông báo trùng. Kiểm tra OTP và quyền của chủ tiệm, nhân viên, quản trị trên môi trường sắp bán. |
| Trước mở rộng | Bộ đọc API có trần 50 trang × 100 bản ghi cho danh mục hoặc một lát thời gian hóa đơn; đến trần có thể trả tập đã đọc. Tra cứu phiếu nhập sử dụng trần riêng và có thể tiếp tục khi nguồn này lỗi. | Cảnh báo dữ liệu thiếu, so tổng bản ghi với POS, chia nhỏ cửa sổ khi cần, và cho người dùng biết nguồn hàng đang về có cập nhật được hay không. |
| Trước mở rộng | Tiến trình đồng bộ và giới hạn tần suất xác thực giữ trạng thái trong bộ nhớ từng tiến trình. Docker khởi chạy hai worker. Khi bật lịch tự động, mỗi worker có thể khởi động bộ lập lịch riêng. | Có một cơ chế điều phối dùng chung. Tái hiện hai yêu cầu hoặc hai worker trên cùng cửa hàng, xác nhận chỉ có một công việc và một kết quả nhất quán. |
| Trước khi triển khai Docker | Kiểm tra cấu hình Compose sau khi thay biến cho thấy ứng dụng trỏ đến PostgreSQL, bật lịch đồng bộ và dùng R2. Cả dịch vụ PostgreSQL và chuỗi kết nối ứng dụng vẫn nhận mật khẩu mặc định của mẫu triển khai. Cổng DB không được công bố ra máy chủ. | Cấp mật khẩu riêng, buộc cấu hình thiếu bí mật phải dừng, thay mật khẩu đồng bộ giữa ứng dụng và DB. Kiểm tra này chỉ đọc cấu hình; Docker Engine trên máy thử không sẵn sàng để chạy thử cả cụm. |
| Trước cam kết dịch vụ | Tài liệu dự án mô tả bản công khai chạy Windows + SQLite qua tunnel. Có cấu hình PostgreSQL và backup hằng ngày. Script backup dẫn đầu ra của `pg_dump` sang `gzip`, nên lỗi phía dump có thể bị che bởi bước nén thành công. | Dùng hạ tầng tách khỏi máy cá nhân, giám sát API và độ mới dữ liệu theo cửa hàng. Kiểm tra lỗi dump, giữ bản sao độc lập và diễn tập khôi phục cả DB, tệp và cấu hình khóa. Ghi thời gian khôi phục và mức mất dữ liệu chấp nhận được. |
| Trước bàn giao | README chỉ dẫn cài `requirements-api.txt` cho backend nhưng tệp này không khai báo đầy đủ lõi tính toán và Uvicorn. Thư mục làm việc có `.env`, SQLite, WAL và bản sao lưu. | Chạy hướng dẫn trên máy sạch, đóng gói từ danh sách tệp được phép, dùng cấu hình ví dụ và dữ liệu đã được phép chia sẻ. Đổi mã bảo mật KiotViet đã gửi trong cuộc trò chuyện rồi cập nhật các kết nối đang sử dụng. |

## 7. Lộ trình ra thị trường

1. **Để nộp ngay:** trình diễn “3 triệu so với 6 triệu” trên cùng kỳ 7 ngày. Trình bày cạnh nhau phạm vi 18/38 mã, bảng sai số tháng 10 và phiếu nhập theo nhà cung cấp. Dùng thông tin tổng hợp hoặc có sự đồng ý của chủ dữ liệu khi trình bày ra ngoài.
2. **Để ký pilot:** chọn vài cửa hàng một chi nhánh, thống nhất người duyệt đơn, thời gian hỗ trợ, mức tồn và điều kiện nhập chuẩn. Ghi đường cơ sở trước pilot. Theo dõi thời gian lập đơn, số dòng chủ tiệm phải sửa, tỷ lệ mã chủ lực thiếu hàng và vốn tồn qua nhiều chu kỳ nhập. Ghi cả thay đổi giá, khuyến mãi và mùa vụ khi so sánh.
3. **Để bán rộng rãi:** đặt tiêu chí phát hành cho luồng đăng ký, đồng bộ, tiền hàng, chốt đơn, thanh toán và phân quyền; xử lý các kiểm thử đang lỗi; đo tải đồng thời và diễn tập phục hồi. Lập quy trình hỗ trợ khi POS đổi khóa, mất mạng, hóa đơn bị sửa hoặc cửa hàng chấm dứt dịch vụ.
4. **Để bán cho chuỗi hoặc phòng mua hàng:** xác minh nhu cầu đa chi nhánh, chuyển kho, phê duyệt theo hạn mức, SSO/MFA và xuất nhật ký kiểm toán trước khi mở rộng phạm vi. Chuẩn bị điều khoản dịch vụ, trách nhiệm hỗ trợ, thời hạn lưu/xóa dữ liệu, danh sách nhà cung cấp xử lý dữ liệu và cách khách lấy lại dữ liệu. Đây là các quyết định vận hành và mua sắm cần thống nhất với khách hàng mục tiêu.

Khi định giá pilot, theo dõi cả chi phí đồng bộ, lưu trữ, lượt hỏi AI và thời gian hỗ trợ mỗi cửa hàng mỗi tháng. Ghi số cửa hàng tiếp tục dùng và sẵn lòng gia hạn sau kỳ thử. Tính được đơn tối ưu và có giao diện thanh toán là hai mốc kỹ thuật; mức giá mà khách thực sự chấp nhận và chi phí để phục vụ họ cần được đo riêng.

## 8. Chất lượng bản phát hành hiện tại

| Phép thử | Kết quả ngày 25/11/2026 | Ý nghĩa |
|---|---|---|
| Python, toàn bộ `tests` và `tests_api` | **211 đạt, 10 lỗi**, tổng 221, chạy 13 phút 05 giây | Cả 10 lỗi nằm trong nhóm API. Các ca liên quan cấu hình và lịch đồng bộ, đề xuất hành động Copilot, phản hồi của dashboard trống, endpoint mẫu đã bỏ và onboarding. Phép thử luồng thật ở mục 3 vẫn chạy được. |
| TypeScript và Vite | **Typecheck đạt, build production thành công** | Bản build tạo cùng tên bundle với trang công khai. Gói JavaScript chính khoảng 1,40 MB trước gzip, khoảng 358 KB sau gzip. Có thể đo thêm thời gian tải trên điện thoại mạng chậm. |
| Vitest, toàn bộ giao diện | **74 đạt, 32 lỗi** trong 106 ca, 7/15 tệp có lỗi | Các nhóm lỗi gồm tài khoản/Copilot (10), tính năng thương mại (1), điều hướng/chức năng chính (5), kết nối KiotViet (3), luồng đơn nhập (11), chuyển phương án sang đơn nhập (1) và thông báo (1). Riêng tệp chuyển phương án đạt 4/4 khi chạy tách. |

Một số kiểm thử vẫn yêu cầu API dữ liệu mẫu trả 200 hoặc cho bật chế độ test; hành vi hiện tại là bỏ endpoint hoặc chặn cấu hình. Có ca kiểm tra câu chữ cũ, cấu trúc phản hồi cũ hoặc bộ chọn giao diện gặp nhiều phần tử cùng nhãn. Nhóm phát triển cần đối chiếu từng ca với nghiệp vụ được duyệt, sửa test lỗi thời và sửa các lỗi sản phẩm tái hiện được. Giữ dữ liệu giả lập trong bộ kiểm thử tích hợp để mô phỏng sự cố POS, đồng thời giữ luồng khách hàng sử dụng KiotViet thật.

## 9. Điểm tham chiếu để tái kiểm tra

- Luồng màn hình kết nối và gọi API nằm trong [ConnectKiotVietPage.tsx](../web/src/pages/ConnectKiotVietPage.tsx). Bộ lấy dữ liệu, phân trang, mặc định mua hàng và thống kê chất lượng nằm trong [pos_sync_service.py](../api/services/pos_sync_service.py).
- Phương pháp kiểm định theo thời gian nằm trong [forecasting.py](../src/forecasting.py). Quy đổi kỳ lập kế hoạch và điều kiện mua nằm trong [engine_adapter.py](../api/services/engine_adapter.py). Phần trăm ngân sách hiển thị nằm trong [OrdersPage.tsx](../web/src/pages/OrdersPage.tsx).
- Điều phối từng tiến trình và triển khai nằm trong [pos_sync_progress.py](../api/services/pos_sync_progress.py), [main.py](../api/main.py) và [Dockerfile](../Dockerfile). Đối chiếu [script backup](../deploy/backup_postgres.sh) với [hướng dẫn sao lưu và khôi phục PostgreSQL](https://www.postgresql.org/docs/16/backup-dump.html).
