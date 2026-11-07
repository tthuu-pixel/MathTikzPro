# MathTikzPro — Mr.Huu

Ứng dụng Windows cho giáo viên Toán: chuyển đổi tài liệu, quản lý hình TikZ,
lọc câu hỏi và quản lý code mẫu. Bản thử nghiệm 0.1.0.

## Cài đặt

Chạy MathTikzPro-Setup-0.1.0.exe. Không cần cài Python.
Ứng dụng dùng MiKTeX/TeX Live có sẵn; không kèm bộ LaTeX.
Trong cài đặt TikZ, chọn đường dẫn pdflatex nếu chưa có trong PATH.
Xem trước cần pdftoppm/pdftocairo hoặc Ghostscript đã có trên máy.
Chuyển Word sang PDF cần Microsoft Word hoặc LibreOffice.
Không có API key nào đi kèm; nhập key của bạn trong Cài đặt & API.

Tệp boloccauhoi.xlsx chưa có trong mã nguồn được cung cấp. Các chức năng
lọc dựa trên bảng này cần đặt tệp của bạn cạnh chương trình hoặc trong
thư mục dữ liệu người dùng. Các chức năng còn lại không yêu cầu tệp này.

## Chạy và kiểm tra mã nguồn

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python mathtikz_pro.py
```

## Đóng gói Windows

Cần Python 3.12 x64, PyInstaller và Inno Setup 6.

```powershell
python -m pip install pyinstaller==6.16.0
python -m PyInstaller --noconfirm --clean --windowed --onedir --name MathTikzPro --collect-all openpyxl mathtikz_pro.py
& 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' installer.iss
```

## Dữ liệu cá nhân

Cấu hình, key và thư viện lưu trong `%USERPROFILE%\.mathtikz_pro`.
Key hiện được lưu dạng văn bản trong cấu hình, chưa dùng kho bảo mật Windows.
Không đưa thư mục dữ liệu này lên GitHub.

## Phạm vi kiểm tra

Đã bổ sung kiểm thử cho lưu JSON và chặn kết quả AI thiếu khối nội dung.
Kiểm tra đếm khối chưa bảo đảm mọi ký tự và dữ kiện toán được giữ nguyên.
Chưa kiểm thử thực tế tất cả nhà cung cấp AI và tài liệu Word/MathType.
