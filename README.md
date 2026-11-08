# MathTikzPro 0.2.0 — Mr.Huu

Bốn tab: chuyển đổi tài liệu, ngân hàng TikZ, lọc câu hỏi và code mẫu.
Bản thử nghiệm Windows 64-bit. Không cần cài Python; dùng bộ LaTeX có sẵn.
Xem [báo cáo rà soát](REVIEW.md) để biết thay đổi và giới hạn.

## Cài đặt

1. Chạy MathTikzPro-Setup-0.2.0.exe, có thể cài đè bản 0.1.0.
2. Vào Cài đặt & API, nhập key, bấm **Tải model khả dụng** rồi chọn model
   hoặc nhập tên model của dịch vụ. Cấu hình đã có được giữ nguyên.
3. Trong cài đặt TikZ, chọn pdflatex nếu chưa tìm thấy. Xem trước cần Poppler
   hoặc Ghostscript; có ô nhập thư mục công cụ PDF → ảnh.
4. Chuyển Word qua PDF cần Microsoft Word. Đọc DOCX trực tiếp hỗ trợ chữ và
   OMML, có thông báo và dấu vị trí cho hình/MathType-OLE chưa trích được.

boloccauhoi.xlsx không đi kèm vì chưa được cung cấp. Có thể đặt bảng của bạn
cạnh chương trình hoặc trong thư mục dữ liệu. Lọc cơ bản và từ khóa thủ công
vẫn dùng được khi thiếu bảng. Kết quả Word chứa văn bản/mã công thức theo
quy tắc ứng dụng; chưa tự biến mã công thức thành đối tượng MathType.

## Dữ liệu và API key

Dữ liệu lưu tại `%USERPROFILE%\.mathtikz_pro`. Key mới được mã hóa DPAPI
theo tài khoản Windows. Cấu hình cũ vẫn đọc được và được mã hóa khi lưu lại.
Muốn chuyển key sang máy/tài khoản khác, dùng Xuất/Nhập key; tệp xuất chủ động
này chứa key dạng văn bản. Không đưa cấu hình hay tệp xuất key lên GitHub.
Tệp JSON hỏng được giữ nguyên và báo rõ lỗi, không bị tự thay bằng tệp rỗng.

## Chạy và kiểm thử

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python mathtikz_pro.py
```

## Đóng gói

Cần Python 3.12 x64, PyInstaller 6.16.0 và Inno Setup 6.

```powershell
python -m pip install pyinstaller==6.16.0
python -m PyInstaller --noconfirm --windowed --onedir --name MathTikzPro --collect-all openpyxl --exclude-module pandas --exclude-module scipy --exclude-module numpy --exclude-module matplotlib mathtikz_pro.py
& 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' installer.iss
```

35 kiểm thử hồi quy đã đạt. API dùng mô phỏng; Word/MathType thực tế và render
thực tế chưa được xác nhận. Trang Làm đẹp LaTeX có **So sánh thay đổi** để
kiểm tra nội dung AI trước khi sử dụng.

