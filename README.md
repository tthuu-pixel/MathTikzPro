# MathTikzPro 0.4.3 — Mr.Huu

Ứng dụng Windows 64-bit để chuyển đổi và chuẩn hóa tài liệu Toán.
Không cần cài Python. Dùng bộ LaTeX đã có trên máy, không đóng kèm bộ TeX.

## Giao diện và chức năng

- Một menu chung: Ảnh, PDF → LaTeX; Ảnh, PDF → Word; Word → LaTeX;
  Chuẩn hóa code Word; Chuẩn hóa code LaTeX; Dữ liệu hình TikZ; Code mẫu; A2Tex-Pro.
- Ảnh và PDF được nạp chung một danh sách, xử lý đúng thứ tự nguồn.
- Kho TikZ mặc định dạng thẻ ảnh; mở cửa sổ riêng khi chỉnh sửa hoặc xem trước.
  Thẻ có Xóa, ZIP và Edit; trình sửa có thông tin hình, mã và ảnh xem trước. Phần Lọc câu hỏi đã được bỏ khỏi giao diện.
- Màu xanh hoàng gia, trắng và vàng; icon SVG tự thiết kế, icon Windows nhiều cỡ.
- Đã bỏ nhóm thiết lập AI nâng cao khỏi cửa sổ cài đặt, giữ cấu hình cũ khi nâng cấp.
- Giữ Code mẫu, thư viện và quy tắc định dạng mã Word/MathType.

## A2Tex-Pro

Mục riêng sau Thư viện, gồm 5 tab:

1. **Biên tập LaTeX:** 4 nhóm công cụ A/B/C/D, xử lý vùng chọn hoặc toàn bộ,
   đồng thời xử lý clipboard nếu bật Cả clipboard. Hoàn tác bằng Ctrl+Z.
   Định dạng, comment, ID, môi trường, danh sách, công thức và đẳng thức.
2. **Biên tập TikZ:** 10 danh mục × 60 vị trí công cụ. Hàng A chèn đoạn mã,
   B mở tham số tịnh tiến/tỉ lệ/màu, C chèn ví dụ hoàn chỉnh. Nhãn công cụ
   hiện khi rê chuột; kéo thanh ngang để xem đủ 20 cột. 1A1–1A10 có hộp dựng
   điểm chuyên biệt. Kho ảnh thực tế có thể lấy mã từ thư viện đã nạp.
   F5 dùng bộ TeX trên máy; có lịch sử thành công, ảnh tham chiếu và OCR theo
   API hiện tại. Tự biên dịch mặc định tắt. Mã đầy đủ giữ preamble của người dùng.
3. **Chuẩn hóa đề thi:** đếm TN/Đúng sai/TLN/TL; sắp nhóm theo yêu cầu,
   giữ đủ câu kể cả khi số câu khác preset. Có tệp hàng loạt và ZIP kết quả.
   Bốn mẫu main là bản article phổ thông có đầu trang chỉnh được, không phải
   bản sao class/style riêng của tác giả. Có thể nhập header riêng.
4. **Tách đề TS10:** lấy câu thứ 1–99 từ một hoặc nhiều đề, xuất gộp/tách,
   báo tên các đề thiếu câu cần lấy.
5. **Xử lý tên file:** danh sách, OCR tên từ ảnh, đổi tên bản sao vào ZIP;
   xuất CSV UTF-8 BOM. Kéo tệp để đổi thứ tự; không đổi tên/xóa file gốc.

Ctrl+8 mở A2Tex-Pro. Ctrl+O/S mở/lưu dự án JSON trong khu vực này;
phông/cỡ chữ, nội dung, tham số, hàng đợi và ảnh tham chiếu được lưu cùng dự án,
không chứa khóa API. Tệp nhị phân gốc chỉ lưu đường dẫn, cần còn trên máy khi
xuất ZIP đổi tên. Các phép dựng mẫu dùng TikZ thuần. OCR cần API và chỉ chạy
khi bấm nút; dữ liệu được gửi đến nhà cung cấp đang chọn. Không dùng QuickLaTeX.
Kết quả OCR có thể sai, cần đối chiếu ảnh trước khi dùng. Thông báo biên dịch dài
có thể xem đầy đủ khi rê chuột lên dòng trạng thái.

Café cho phép chọn ảnh QR do người dùng cung cấp; không nhúng thông tin nhận tiền.

## Tự đọc kho trên Google Drive

Ứng dụng tự đọc `I:\My Drive\kho-tikz` khi khởi động, khi mở Dữ liệu hình TikZ,
và khi bấm Tải lại. Cần Google Drive for desktop đang chạy và thư mục đã đồng bộ.
Kho dùng định dạng xuất từ MATHTIKZ: `index.json` có danh sách `hinh`, đường dẫn `ma`,
`anh`, `pic` và tệp tùy chọn `macro-chung.tex`. Mã được đọc nền; ảnh xem trước được
lưu đệm trên máy, không cần biên dịch lại mọi hình.

Đổi vị trí tại Dữ liệu hình TikZ → Kho Drive. Tìm theo tên, chủ đề,
từ khóa có hoặc không dấu. Kho gốc chỉ đọc; Lưu code tạo bản sao trong ngân hàng
riêng. Tệp đang thiếu hoặc chưa đồng bộ được báo ở trạng thái kho, không xóa
ngân hàng riêng. Chương trình không dùng tài khoản/kết nối Drive của Codex.

## Thẻ hình và trình sửa

Thẻ hiển thị ảnh, tên, loại và mô tả, kèm Xóa / ZIP / Edit. Hình được chọn có
viền xanh đậm, nền đổi màu, nhãn Đã chọn và bộ đếm. Giữ Ctrl để chọn nhiều hình.
Trình sửa có tên, loại, khối, chủ đề, từ khóa, mô tả và nhóm. Sáu nút ở cuối:
Build hình (F5), Lưu nháp trên máy, Lưu vào kho, Copy mã, Tải .tex, Tải ảnh.
Nhập .tex cũng đọc lại bản nháp JSON. Lưu vào kho là ngân hàng riêng trên máy;
hình Drive được tạo bản sao riêng. Nút Xóa trên hình Drive bị khóa. Nút Xóa các hình đã chọn chỉ xóa hình
lưu riêng trên máy và bỏ qua hình Drive trong cùng lượt chọn.
ZIP gồm figure.tex, macro.tex, metadata.json và preview.png nếu đã có ảnh.
Build chỉ cập nhật ảnh xem trước; bấm Lưu vào kho để lưu thay đổi mã và thông tin.

## Cài đặt

1. Chạy MathTikzPro-Setup-0.4.3.exe, có thể cài đè bản cũ.
2. Vào Cài đặt & API, nhập key rồi tải/chọn model của dịch vụ.
3. Trong Cài đặt & API → Cài đặt biên dịch LaTeX, chọn pdflatex nếu chưa tìm thấy.
   Xem trước cần Poppler hoặc Ghostscript có sẵn trên máy.
4. Chuyển Word qua PDF cần Microsoft Word. Đọc DOCX trực tiếp hỗ trợ chữ và OMML;
   có dấu vị trí cho hình/MathType-OLE chưa trích được.

Kết quả Word chứa văn bản và mã công thức theo quy tắc Word của ứng dụng;
chưa tự biến mã công thức thành đối tượng MathType.

## Chuẩn hóa và dữ liệu

Quy tắc LaTeX được đóng kèm trong thư mục rules từ skill chuan-hoa-latex-toan
của người dùng. Bảo toàn nội dung toán học, thứ tự, phương án và lời giải nguồn.
Không tự tạo lời giải mới khi chỉ chuẩn hóa. Muốn bổ sung lời giải, chọn riêng
Bổ sung lời giải. Có nút So sánh để kiểm tra nội dung trước khi dùng.
Nguyên tắc bảo toàn nguồn cũng được áp dụng cho Word; định dạng Word giữ nguyên.

Dữ liệu lưu tại `%USERPROFILE%\.mathtikz_pro`. Key được mã hóa DPAPI theo tài khoản
Windows. Tệp xuất key chủ động chứa key dạng văn bản; không đưa lên GitHub.
Tệp JSON hỏng được giữ nguyên và báo lỗi. Repo không kèm key hay tài liệu cá nhân.

## Chạy và kiểm tra

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python mathtikz_pro.py
```

68 kiểm thử đạt, gồm luồng dữ liệu cũ, menu mới, ảnh/PDF trộn, lưu mẫu và lưu code hình.
Kiểm thử AI dùng mô phỏng; chất lượng kết quả phụ thuộc model và tài liệu nguồn.
Word/MathType và render với bộ TeX của máy người dùng cần được thử thực tế.

## Đóng gói

Dùng workflow Build Windows installer trên GitHub Actions, hoặc Python 3.12 x64,
PyInstaller 6.16.0 và Inno Setup 6:

```powershell
python -m pip install pyinstaller==6.16.0
python -m PyInstaller --noconfirm --windowed --onedir --name MathTikzPro --icon assets/app.ico --add-data "assets;assets" --add-data "rules;rules" --collect-all openpyxl --exclude-module pandas --exclude-module scipy --exclude-module numpy --exclude-module matplotlib mathtikz_pro.py
& 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' installer.iss
```

Xem [báo cáo rà soát](REVIEW.md) để biết các thay đổi trước đó.
