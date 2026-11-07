# Rà soát ban đầu — 08/11/2026

## Đã sửa trong 0.1.0

- **Cao:** `LatexBeautifyWorker.run` từng chấp nhận đầu ra giảm số câu,
  hình và lời giải rồi chuyển sang bước tiếp theo. Nay dừng bước đó,
  giữ kết quả trước đó. Bước viết lời giải cũng phải giữ lời giải có sẵn.
- **Cao:** `MainWindow.closeEvent` trước đây chỉ chờ mỗi QThread vài giây
  rồi vẫn thoát, bỏ sót luồng thumbnail và render tự động. Nay gửi yêu cầu
  dừng, giữ tham chiếu luồng và đợi kết thúc qua bộ hẹn giờ để giao diện
  không bị khóa trong lúc chờ. Không cưỡng bức hủy luồng.
- **Vừa:** `save_cfg` ghi trực tiếp vào cấu hình. Nay dùng tệp tạm riêng,
  đóng tệp và thay thế sau khi ghi hoàn tất. Thư viện đã dùng tệp tạm
  từ trước; nay thư viện và tiến độ cũng dùng tên tạm riêng để tránh
  nhiều tác vụ cùng dùng một tên `.tmp`.
- Bổ sung openpyxl vào danh sách phụ thuộc, hướng dẫn cài đặt và kịch bản
  tạo bản cài Windows không kèm bộ LaTeX.

## Còn cần xử lý hoặc kiểm thử

- **Cao:** Đếm khối không phát hiện trường hợp AI sửa dữ kiện, làm thiếu
  đoạn văn trong cùng một câu hoặc thay một hình bằng hình khác. Cần
  kiểm tra nội dung theo từng câu và cho người dùng so sánh thay đổi.
- **Vừa:** `_call_openai` chưa đưa `max_output_tokens` trong cấu hình
  vào yêu cầu gửi đi và chưa từ chối đầu ra có `finish_reason=length`.
  Cần xác nhận tham số phù hợp với từng model và dịch vụ tương thích.
- **Vừa:** `split_text_chunks` cắt theo dòng, có thể chia giữa một câu,
  lời giải hoặc môi trường TikZ. Cần chia theo cấu trúc LaTeX và kiểm thử
  tài liệu dài trước khi thay đổi cách chia.
- **Vừa:** `file_task_key` dựa trên đường dẫn, dung lượng và thời gian
  sửa làm tròn giây; không bao gồm cấu hình hay quy tắc chuẩn hóa.
  Thay đổi quy tắc rồi tiếp tục tiến độ có thể ghép kết quả khác quy tắc.
- **Vừa:** API key hiện lưu dạng văn bản trong config.json. Kho riêng tư
  không thay thế bảo vệ key trên máy; bản này không tải cấu hình lên repo.
- **Vừa:** Hàm biên dịch tạo thư mục tạm nhưng chưa có vòng đời dọn dẹp
  đầy đủ sau khi ảnh xem trước không còn được dùng.
- **Vừa:** Chức năng PDF chia toàn bộ trang thành bytes và giữ trong RAM;
  cần thử tài liệu nhiều trang và ảnh nặng.
- **Vừa:** Bộ lọc tùy chỉnh phụ thuộc boloccauhoi.xlsx chưa được cung cấp.
  Chưa tạo dữ liệu thay thế để tránh thay đổi tiêu chí của người dùng.
- Danh sách model, hạn mức và hỗ trợ PDF của từng nhà cung cấp cần kiểm tra
  với tài khoản thực tế; chưa xác nhận mọi model ghi sẵn đều sử dụng được.
- Hộp thoại quét, tạo hình AI và luồng chuyển Word cần kiểm thử thêm khi
  hủy, đóng hộp thoại và gặp lỗi mạng.

## Xác minh

- 5 kiểm thử hồi quy: lưu thất bại giữ tệp cũ, dọn tệp tạm khi lỗi thay
  thế, chặn mất câu, chặn mất lời giải, chấp nhận kết quả giữ đủ khối.
- Đã tạo cửa sổ đủ 4 tab với thư mục dữ liệu thử riêng; kiểm tra đóng
  cửa sổ phải chờ QThread đang chạy kết thúc.
- Chưa gọi API có tính phí, chưa kiểm thử toàn bộ Word/MathType và chưa
  coi đây là bản đã sẵn sàng sử dụng rộng rãi.
