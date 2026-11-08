# Sửa hiển thị ảnh 0.3.3 — 08/11/2026

- Đổi icon chương trình sang bút và đường cong (mẫu B được người dùng chọn); áp dụng cho EXE, bộ cài,
  cửa sổ và shortcut để phân biệt với icon hình học tam giác.
- Thêm Xóa các hình đã chọn: chỉ xóa bản lưu riêng, giữ hình Drive và báo số
  lượng bỏ qua. Khóa Xóa trên thẻ Drive; không còn ẩn hình Drive.
- Vẽ ảnh vào hình chữ nhật đích rõ ràng theo tọa độ giao diện, tránh ảnh thu nhỏ
  và lệch khi Windows dùng mức phóng đại 125%, 150% hoặc 200%.
- Cắt khoảng trắng/trong suốt chỉ ở bản hiển thị, bảo toàn tỉ lệ và đường nét;
  không sửa ảnh nguồn hay mã TikZ. Đọc ảnh từ cache gốc thay cho ảnh icon đã thu nhỏ.
- Chừa hàng riêng cho Xóa / ZIP / Edit; mở rộng vùng ảnh và chuyển nhãn Đã chọn
  xuống phần thông tin. Bỏ tooltip tên trùng lặp che ảnh.
- Thêm kiểm tra vị trí và độ lớn ảnh thực vẽ ở bốn mức phóng đại Windows,
  ảnh nền trắng/trong suốt và ảnh trống. Tổng 68 kiểm thử đạt.

---

# Cập nhật 0.3.2 — 08/11/2026

- Thẻ hình dạng dọc với Xóa / ZIP / Edit, tên, loại và mô tả.
- Bỏ menu công cụ phụ và tìm AI khỏi giao diện kho; giữ kết nối Kho Drive.
- Trình sửa hai vùng mã/ảnh, đủ 7 trường metadata và sáu nút thao tác theo mẫu.
- Thêm xuất ZIP, mã .tex, ảnh PNG và lưu/nhập lại nháp JSON.
- Build không tự lưu thay đổi mã; kết quả chưa lưu không ghi đè thumbnail mã gốc.
- Xóa hình Drive là ẩn cục bộ, không ghi vào kho; chọn lại kho để khôi phục.
- Trạng thái chọn có viền đậm, nền khác, nhãn và số lượng, không chỉ dựa vào màu.
- 61 kiểm thử đạt, có kiểm tra metadata, xóa/ẩn và xuất không lộ dữ liệu cấu hình.

---

# Sửa lỗi 0.3.1 — 08/11/2026

- Nguyên nhân lỗi `File ended while scanning use of \pgfkeys@qset`: bộ trích macro
  cũ chỉ đọc số lớp ngoặc hữu hạn và gom nhiều dòng thành một dòng, làm comment `%`
  nuốt phần còn lại hoặc cắt ngang định nghĩa `\tikzset`.
- Đọc ngoặc cân bằng với độ sâu bất kỳ, bảo toàn dòng/comment/thứ tự và không cắt
  macro dài. Khi render dữ liệu đã nhập cũ, chỉ khôi phục các khai báo hoàn chỉnh
  từ khối phụ thuộc hỏng; không sửa mã hình gốc.
- Đọc nền kho MATHTIKZ ở đường dẫn Drive đã chọn, mặc định I:\My Drive\kho-tikz.
  Nhận đúng schema `hinh`, `ma`, `anh`, `macro-chung.tex`, dùng ảnh có sẵn và tìm
  theo metadata không dấu. Dữ liệu kho chỉ đọc; sửa/lưu tạo bản sao riêng.
- Thử với cấu trúc danh mục thực tế 110 mục và một mã nguồn tải từ kho; mã nguồn
  giữ nguyên. 56 kiểm thử tự động đạt, gồm hồi quy macro, giới hạn đường dẫn,
  đọc lại mã cập nhật, hủy đọc, tệp thiếu và lưu bản sao riêng.

---

# Cập nhật 0.3.0 — 08/11/2026

- Thiết kế lại toàn bộ khung giao diện và icon SVG/Windows theo hướng xanh hoàng gia,
  trắng, điểm nhấn vàng; họa tiết hình học nền nhẹ. Vùng nhập và code có nền sáng.
- Gom ảnh/PDF thành hai luồng đầu ra, hỗ trợ trộn nguồn và giữ thứ tự.
- Đổi tên hai mục chuẩn hóa; bỏ nhóm thiết lập nâng cao và trang Lọc câu hỏi.
- Kho TikZ dùng thẻ ảnh co giãn, mở trình sửa riêng; giữ công cụ phụ trong menu Thêm.
- Sửa lưu code từ dữ liệu item Qt: cập nhật đúng đối tượng trong thư viện.
- Giữ chức năng Code mẫu và nguyên vẹn bộ quy tắc định dạng Word gốc.
- Đóng kèm bản quy tắc LaTeX từ skill người dùng, tách chuẩn hóa và giải bài.
- Icon chương trình có đủ cỡ 16–256 px, dùng chung cho ứng dụng và bộ cài.
- 45 kiểm thử đạt; kiểm tra tạo/chuyển/đóng giao diện và đọc tài nguyên đóng gói.
- Không kèm bộ TeX, API key, thư viện hay tài liệu cá nhân.

Báo cáo bên dưới là lịch sử rà soát bản 0.2.0; trang Lọc câu hỏi đã được bỏ ở 0.3.0.

---

# Rà soát 0.2.0 — 08/11/2026

Đã rà soát các luồng của bốn tab và các hàm dùng chung. Mã gốc và 0.1.0
vẫn có trong lịch sử Git để đối chiếu.

## Các lỗi và điểm bất hợp lý đã điều chỉnh

| Phần | Điều chỉnh |
|---|---|
| Tiến độ ảnh | Theo nội dung/thứ tự ảnh, không chỉ theo số lượng |
| Tiến độ tệp | Băm nội dung và cấu hình thay vì dung lượng/thời gian làm tròn |
| Văn bản chỉnh sửa | Băm văn bản đang xử lý; không nối kết quả theo nội dung cũ |
| Tiến độ hỏng | Kiểm tra tổng số, chỉ số và kết quả trước khi tiếp tục |
| PDF lớn | Chỉ tuần tự hóa trang sắp gửi, đóng tệp sau tác vụ |
| Chia tài liệu | Không cắt giữa môi trường, nhóm ngoặc và công thức |
| AI mất khối | Kiểm tra từng phần và từng bước; giữ kết quả trước bước lỗi |
| AI bị cắt | Kiểm tra lý do kết thúc của cả ba giao thức |
| OpenAI | Truyền giới hạn đầu ra phù hợp giao thức; cho sửa token/timeout |
| Gemini | Không ghép phần thought vào văn bản kết quả |
| Địa chỉ API | Không lặp /v1 hoặc /v1beta; kiểm tra URL và HTTPS |
| Danh sách model | Lấy từ dịch vụ thay cho tên ghi cứng; vẫn cho nhập thủ công |
| API key | Mã hóa DPAPI khi lưu trên Windows; vẫn đọc cấu hình cũ |
| Vòng xoay key | Tách trạng thái theo dịch vụ và địa chỉ máy chủ |
| Giao diện chờ AI | Gọi mạng ở nền, có tiến độ và hủy, không khóa giao diện |
| QThread | Giữ tham chiếu tới finished, kể cả luồng thuộc hộp thoại |
| Dừng | Kiểm tra hủy khi chờ và giữa các phần |
| Word đang mở | Không dùng/ẩn cửa sổ Word của người dùng; tạo phiên riêng |
| Word treo COM | Tiến trình phụ có thời hạn cho toàn bộ quá trình xuất PDF |
| Word lỗi/hủy | Thu hồi tiến trình và phiên Word sở hữu, dọn bản sao/tệp tạm |
| Hình Word | Đánh dấu vị trí và báo rõ nội dung chưa trích được |
| Công thức OMML | Bọc cơ số nhiều hạng trước số mũ/chỉ số; eqArr dùng gathered |
| Lọc AI | Chuỗi false không còn thành true; từ chối nhãn thiếu/sai/trùng |
| Câu gốc | Bộ lọc dùng bản sao, không ghi nhãn AI vào câu đã nạp |
| Thiếu Excel | Vẫn lọc cơ bản, tên nguồn và từ khóa thủ công |
| Lọc lớp | Không đưa câu chưa rõ lớp vào lớp đã chọn |
| Tắt sắp xếp | Giữ thứ tự nguồn, không đảo thành khó→dễ |
| Parser TeX | Bỏ qua comment/verbatim; chỉ nhập khối TikZ hoàn chỉnh |
| Render đến chậm | Gắn ID và mã gốc, không ghi ảnh vào hình khác đang chọn |
| Render hàng loạt | Trang được xếp theo số; nạp đúng trường deps |
| Lỗi môi trường | Không lưu mọi hình thành lỗi cố định khi công cụ gặp vấn đề |
| Công cụ ảnh | Không gọi nhầm convert.exe của Windows; báo lỗi công cụ rõ hơn |
| Tìm công cụ | Thêm thư mục phổ biến và đường dẫn công cụ do người dùng nhập |
| Tệp render | Quản lý và dọn các thư mục do ứng dụng tạo |
| Tìm hình AI | Cập nhật cả bảng/lưới, đầy đủ cột, đúng thứ tự kết quả |
| Nhận dạng lớp/bài | Chuẩn hóa Lớp 9, xác nhận mã bài theo danh mục |
| Dữ liệu hỏng | Báo lỗi và giữ tệp cũ thay vì âm thầm nhận danh sách rỗng |
| Xuất tệp | Ghi tệp tạm rồi thay thế, tránh hỏng kết quả cũ khi lỗi |
| Chuẩn hóa riêng | Không kèm yêu cầu vẽ hình nếu chưa chọn bước vẽ hình |
| Kiểm tra kết quả | Có nút so sánh mã gốc/kết quả trong trang Làm đẹp LaTeX |

## Kiểm chứng và giới hạn

- **35 kiểm thử tự động đạt**, không dùng key thật hoặc phát sinh lượt AI có phí.
- Đã kiểm tra tạo bốn tab, cài đặt, lưu/đọc key mã hóa, phản hồi giao diện khi
  gọi AI, render đến chậm, bảng/lưới tìm kiếm và đóng cửa sổ có luồng chạy.
- Kiểm thử trên Windows GitHub đã đạt 35 bài và kiểm tra bản .exe đóng gói:
  mở đủ bốn tab, hiện cửa sổ và đóng bình thường. Bản phát hành được tạo bởi
  luồng đóng gói đã vượt kiểm tra này; chưa chạy trình cài lên cấu hình thật.
- Thử gọi bộ TeX Live trên máy bị Windows trả **lỗi hệ thống 623** lúc khởi
  chạy pdflatex. **Chưa xác nhận render thực tế thành công**. Nhánh lỗi/dọn
  tệp tạm đã được kiểm tra; không tự thay bộ LaTeX trên máy.
- Chưa xuất thật qua Microsoft Word/MathType hoặc gọi trực tiếp các nhà cung
  cấp AI bằng tài khoản có phí. Timeout/hủy Word đã được kiểm thử mô phỏng.
- AI có thể sửa sai dữ kiện dù đủ số khối. So sánh thay đổi hỗ trợ kiểm tra,
  không thay thế việc đọc lại nội dung toán.
- boloccauhoi.xlsx chưa được cung cấp, chưa kiểm tra các quy tắc riêng trong đó.
- Một yêu cầu HTTP đang gửi có thể tiếp tục tới khi phản hồi/timeout sau khi
  bấm Dừng; ứng dụng giữ luồng an toàn và không dùng kết quả sau khi hủy.
- Không tự xóa dữ liệu hỏng, đổi model đã cấu hình hoặc cài thêm bộ LaTeX.

## Tài liệu giao thức đối chiếu

- [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)
- [OpenAI model list](https://developers.openai.com/api/reference/resources/models/methods/list)
- [Claude stop reasons](https://platform.claude.com/docs/en/build-with-claude/handling-stop-reasons)
- [Claude model list](https://platform.claude.com/docs/en/api/models/list)
- [Gemini generation API](https://ai.google.dev/api/generate-content)
- [DeepSeek vision](https://api-docs.deepseek.com/guides/vision/)



## 0.4.0 — A2Tex-Pro

- Khu vực độc lập sau Thư viện, 5 tab native; dùng chung API và bộ TeX cài trên máy.
- Công cụ LaTeX xử lý vùng chọn/toàn bộ và clipboard độc lập trong một lần bấm;
  có Undo/Redo. Bảo vệ TikZ, comment, verbatim và text trong công thức.
- Công thức đối xứng, vị tự, phép quay, chân chiếu, trọng tâm/trực tâm dùng TikZ calc.
  10 danh mục, 3 hàng công cụ, không có nút trống. Mẫu thêm ngoài 1A1–1A10 do
  người dùng cho phép lựa chọn theo danh mục. Không khẳng định 600 mẫu đã được
  biên dịch thành công trên mọi phiên bản TeX; cần kiểm tra hình theo dữ kiện riêng.
- Chuẩn hóa đề không cắt câu theo preset; chỉ báo lệch số lượng. Tách TS10 báo đề thiếu câu.
- Lưu dự án có phiên bản và kiểm tra kiểu; không đưa cấu hình providers/key vào dự án.
- Đổi tên chỉ ghi bản sao trong ZIP; file gốc không bị ghi/xóa. CSV có BOM và phòng công thức.
- 4 kiểu main là mẫu article chỉnh được vì đặc tả không kèm class/style gốc.
- Kiểm thử AI dùng giả lập, không phát sinh yêu cầu API trả phí. Bộ TeX trên máy
  bị môi trường chạy lệnh chặn (WinError 623); không coi kiểm thử render giả lập là
  xác nhận biên dịch thực tế. Installer được kiểm tra khởi động riêng trên Windows CI.
