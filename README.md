# MathTikzPro 0.4.5 — Mr.Huu

Ứng dụng Windows 64-bit để chuyển đổi và chuẩn hóa tài liệu Toán.
Không cần cài Python. Dùng bộ LaTeX đã có trên máy, không đóng kèm bộ TeX.

## Giao diện và chức năng

- Một menu chung: Ảnh, PDF → LaTeX; Ảnh, PDF → Word; Word → LaTeX;
  Chuẩn hóa code Word; Chuẩn hóa code LaTeX; Dữ liệu hình TikZ; Code mẫu.
- Ảnh và PDF được nạp chung một danh sách, xử lý đúng thứ tự nguồn.
- Kho TikZ mặc định dạng thẻ ảnh; mở cửa sổ riêng khi chỉnh sửa hoặc xem trước.
  Thẻ có Xóa, ZIP và Edit; trình sửa có thông tin hình, mã và ảnh xem trước. Phần Lọc câu hỏi đã được bỏ khỏi giao diện.
- Kho TikZ chọn được 6, 7 hoặc 8 hình mỗi hàng và sắp xếp theo mới nhất, cũ nhất, tên,
  chủ đề hoặc khối lớp. Sửa một hình Drive rồi lưu chỉ tạo một bản sao riêng, bản sao này thay thẻ gốc.
- Màu xanh hoàng gia, trắng và vàng; icon SVG tự thiết kế, icon Windows nhiều cỡ.
- Đã bỏ nhóm thiết lập AI nâng cao khỏi cửa sổ cài đặt, giữ cấu hình cũ khi nâng cấp.
- Giữ Code mẫu, thư viện và quy tắc định dạng mã Word/MathType.

## Tự đọc kho trên Google Drive

Ứng dụng tự đọc `I:\My Drive\kho-tikz` khi khởi động, khi mở Dữ liệu hình TikZ,
và khi bấm Tải lại. Cần Google Drive for desktop đang chạy và thư mục đã đồng bộ.
Kho dùng định dạng xuất từ MATHTIKZ: `index.json` có danh sách `hinh`, đường dẫn `ma`,
`anh`, `pic` và tệp tùy chọn `macro-chung.tex`. Mã được đọc nền; ảnh xem trước được
lưu đệm trên máy, không cần biên dịch lại mọi hình.

Đổi vị trí tại Dữ liệu hình TikZ → Kho Drive. Tìm theo tên, chủ đề,
từ khóa có hoặc không dấu. Lưu code ghi vào ngân hàng riêng trên máy; hình Drive
được tạo một bản sao riêng. Tệp đang thiếu hoặc chưa đồng bộ được báo ở trạng thái kho, không xóa
ngân hàng riêng. Chương trình không dùng tài khoản/kết nối Drive của Codex.

Web MATHTIKZ không còn dùng; kho-tikz là nơi lưu chính và app ghi vào đó theo cùng định dạng.

- Đồng bộ vào kho: ghi mọi hình trong ngân hàng riêng (hình mới và hình Drive đã sửa)
  vào kho-tikz: tệp `hinh/<nhóm>/<tên>.tex`, `pic/<tenPic>.tex`, ảnh `anh/...png` nếu đã Build,
  rồi cập nhật `index.json` (giữ nguyên các mục và trường khác). Hình Drive đã sửa ghi đè đúng mục cũ.
  Ghi xong, các hình này được bỏ khỏi ngân hàng riêng và hiện từ kho. Nếu hình trong kho đã đổi
  sau khi sửa trên máy, app báo trước khi ghi đè.
- Đồng bộ từ kho: đọc lại kho-tikz và báo số hình mới, cập nhật, đã xóa.
- Thêm nhiều hình: chọn cùng lúc nhiều file `.tex`; mỗi khối `tikzpicture` thành một hình,
  tên theo tên file. Hộp thoại xem lại bỏ qua hình trùng với kho, cho sửa tên và áp dụng chung
  loại, khối lớp, nhóm, chủ đề. Thêm xong app tự tạo ảnh xem trước và (tùy chọn) ghi luôn vào kho-tikz.
  File cùng tên với hình đã có trong kho được đánh dấu "Thay bản cũ": app ghi đè đúng mục cũ
  (giữ tệp mã, tên pic, thông tin), không tạo thêm bản sao `ten2`, `ten3` trong `pic/`.
- Dọn kho: khi kho có mục trỏ tới tệp mã đã bị xóa tay trong Drive (hiện "N lưu ý"), nút
  "Dọn kho" bỏ các mục đó khỏi `index.json` cùng tệp pic và ảnh đi kèm, sau khi hỏi xác nhận.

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

1. Chạy MathTikzPro-Setup-0.4.5.exe, có thể cài đè bản cũ.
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

87 kiểm thử đạt, gồm luồng dữ liệu cũ, menu mới, ảnh/PDF trộn, lưu mẫu và lưu code hình.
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
