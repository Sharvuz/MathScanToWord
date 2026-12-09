# MathScanToWord — Công Cụ Số Hóa PDF Scan & Đề Thi Toán Sang Word (OMML / MathType)

Phần mềm Desktop Windows gọn nhẹ, tốc độ cao chuyên số hóa **sách giáo khoa scan, đề thi photocopy, tài liệu Toán – KHTN** (PDF hoặc Ảnh chụp) sang **Microsoft Word (`.docx`)** với công thức toán chuẩn **OMML Native / MathType**, tự động làm sạch ảnh scan 300 DPI, cắt/vẽ lại hình học Vector và dàn trang trắc nghiệm chuẩn Bộ GD&ĐT.

---

## 🌟 CÁC TÍNH NĂNG CHUYÊN SÂU CHO PDF SCAN

### 1. Pipeline Xử Lý Ảnh PDF Scan Thế Hệ Mới (300 DPI + OpenCV)
- **Tự động phân loại Trang Scan vs. PDF Điện Tử (`Smart Scan Classifier`)**:
  - Trang Scan / Photocopy tự động được nâng độ phân giải kết xuất lên **300 DPI** (giữ siêu nét các số mũ nhỏ $x^{2n-1}$, chỉ số dưới $a_{k+1}$, ký hiệu góc/vectơ mờ) và chạy qua bộ lọc làm sạch OpenCV.
  - Trang PDF vector gốc được kết xuất trực tiếp ở **250 DPI**, bỏ qua tẩy ngưỡng để không làm gai chữ và tăng tốc gấp 3 lần.
- **Cắt sạch viền đen máy photocopy (`Scanner Border Trimmer`)**: Tự động xóa các dải viền đen dày ở 4 mép giấy scan trước khi tính góc xoay nghiêng và trước khi tách cột.
- **Khử con dấu mộc đỏ trường học (`Red Stamp Suppressor`)**: Tự động lọc bỏ mực dấu đỏ (*"ĐỀ CHÍNH THỨC"*, dấu trường) đè lên đề bài mà vẫn giữ nguyên vẹn nét chữ đen bên dưới cũng như các đường đồ thị màu xanh.
- **Tẩy trắng nền giấy ố vàng & Bảo toàn nét mờ (`CLAHE + Illumination Division`)**: Khử bóng gáy sách, giữ liền mạch nét gạch phân số mảnh và hình vẽ bút chì mờ, tự động xoay dựng đứng trang quét ngang 90°/270° và nắn phẳng ảnh chụp điện thoại.
- **Tự động bóc tách đề/sách in 2 cột dọc (`Two-Column Splitter`)**: Nhận diện vách ngăn hoặc rãnh trắng giữa 2 cột, đọc tuần tự Cột trái $\rightarrow$ Cột phải, không bao giờ nhảy dòng ngang.

### 2. Công Thức Toán Word OMML Đa Máy (Chạy Được Cả Khi Chưa Cài MS Office)
- Tự động chuyển công thức LaTeX sang **Equation OMML gốc của Word** (chỉnh sửa trực tiếp trong Word, không bắt buộc cài MathType).
- **Cơ chế kép thông minh**: Tự dò `MML2OMML.XSL` của Microsoft Office qua Windows Registry (hỗ trợ cài Office ở mọi ổ đĩa `C:\`, `D:\`), đồng thời tích hợp bộ chuyển đổi thuần Python **`mathml2omml`** làm dự phòng tự động — đảm bảo **100% máy tính mới chưa cài Office vẫn xuất được file Word có công thức chuẩn**.
- Tương thích hoàn toàn với chế độ **MathType Toggle TeX (`Alt + \`)** và xuất song song file **LaTeX (`.tex`)** cho TeXmaker / Overleaf.

### 3. Cắt Hình Chuẩn Viền & Họa Sĩ AI Vẽ Lại Hình Học 300 DPI
- **Contour Auto-Snap & Blank Rejector**: Tự động hút khít khung cắt quanh hình vẽ và tên đỉnh ($A, B, C$), tách bỏ dòng chữ đề bài bị dính và loại bỏ khung hình rỗng/nhiễu.
- **AI Geometry Artist**: Tự động tái tạo hình học phẳng 2D, hình không gian 3D (đúng quy tắc nét đứt `--` cho cạnh khuất, nét liền `-` cho cạnh nhìn thấy) và đồ thị hàm số $Oxy$ thành ảnh Vector 300 DPI sắc nét.
- Hộp thoại **Xem lại & Chỉnh hình ảnh**: Cho phép bật/tắt từng hình, kéo chỉnh khung cắt bằng chuột hoặc đổi qua lại giữa `[Ảnh gốc]` và `[✨ Hình AI vẽ lại]`.

### 4. Đối Chiếu Trực Tiếp, Sửa Chữ Xuất Lại Word Tức Thì & Chống Đứt Gãy Trang Dài
- **Khung đối chiếu song song (Side-by-Side Diff)**: Xem trang scan gốc bên trái và văn bản LaTeX bên phải ngay khi từng trang hoàn tất.
- **`🔄 Quét lại trang này`**: Quét lại riêng 1 trang bất kỳ bị mờ/lỗi mà không cần chạy lại cả cuốn sách.
- **`💾 Lưu sửa chữ & Xuất lại Word`**: Gõ sửa trực tiếp văn bản/công thức trên giao diện và kết xuất lại file `.docx` trong 1 giây không tốn lượt gọi AI.
- **Tự động chia nửa trang (`Halved-Page Fallback`)**: Vượt bộ lọc bản quyền Google (`RECITATION`) và tự động chia đôi trang đề quá dày chữ chạm trần `MAX_TOKENS`, kết hợp **cô lập lỗi từng trang** giúp xử lý sách 100–400 trang an toàn tuyệt đối.

---

## 🚀 HƯỚNG DẪN CÀI ĐẶT & CHUYỂN SANG MÁY TÍNH MỚI (CHƯA CÓ MÔI TRƯỜNG)

Bạn có **2 cách chuẩn** để mang phần mềm sang bất kỳ máy tính Windows mới nào chạy y hệt máy hiện tại:

### Cách 1: Đóng gói Bản Portable `.EXE` (Khuyên dùng cho máy chưa cài Python / Git)
1. **Trên máy hiện tại của bạn**:
   - Mở tab **`⚙ Quản lý API Keys`** $\rightarrow$ bấm **`📤 Xuất Keys ra file (.json)`** để lưu file `gemini_keys_backup.json` (chứa toàn bộ danh sách API Keys và cấu hình luồng của bạn).
   - Nhấp đúp chạy file **`DONG_GOI_PORTABLE_EXE.bat`**. Sau ~1–2 phút, bản độc lập sẽ được đóng gói gọn gàng tại thư mục `dist\MathScanToWord\`.
2. **Mang sang máy tính mới**:
   - Nén thư mục `dist\MathScanToWord\` thành file `.zip` (hoặc tải file `MathScanToWord_Portable_Windows.zip` từ mục **Actions / Releases** trên GitHub của bạn), chép kèm file `gemini_keys_backup.json` sang máy mới và giải nén.
   - Nhấp đúp **`MathScanToWord.exe`** để mở phần mềm ngay lập tức (không cần cài Python!).
   - Vào tab **`⚙ Quản lý API Keys`** $\rightarrow$ bấm **`📥 Nhập Keys từ file (.json)`** $\rightarrow$ chọn file `gemini_keys_backup.json` là chạy giống 100% máy gốc!

---

### Cách 2: Clone từ GitHub & Chạy 1-Click Tự Động Thiết Lập Môi Trường
Dành cho máy mới muốn đồng bộ mã nguồn trực tiếp từ GitHub:

1. **Tải mã nguồn về máy mới** (bằng Git hoặc tải ZIP từ GitHub):
   ```powershell
   git clone https://github.com/Sharvuz/MathScanToWord.git
   cd MathScanToWord
   ```
2. **Nhấp đúp vào file `CHAY_TOOL_GIAO_DIEN.bat`**:
   - Nếu máy mới **chưa có Python**: Script sẽ hỏi bạn nhấn `Y` để **tự động tải và cài đặt Python 3.12** qua Windows `winget` (hoặc hướng dẫn cài Python 3.12 trong 1 phút).
   - Khi đã có Python: Script tự động tạo môi trường ảo `.venv`, tự động cài toàn bộ thư viện trong `requirements.txt`, tự khởi tạo `config.json` sạch và mở thẳng giao diện phần mềm lên!
3. **Nạp danh sách API Keys**:
   - Vào tab **`⚙ Quản lý API Keys`**, bấm **`📥 Nhập Keys từ file (.json)`** (hoặc copy nhiều dòng key rồi bấm **`📋 Dán nhiều Keys`**), sau đó bấm **`🩺 Kiểm tra tất cả Keys`** và **`💾 LƯU CẤU HÌNH VÀO FILE`**.

---

## 📂 CẤU TRÚC THƯ MỤC DỰ ÁN (BẢN DESKTOP TINH GỌN)

```text
MathScanToWord/
├── core/
│   ├── app_paths.py           # Quản lý đường dẫn chuẩn cho cả Python & Portable .EXE
│   ├── ai_figure_artist.py    # Họa sĩ AI vẽ lại hình học 2D/3D/Đồ thị Vector 300 DPI
│   ├── cache_manager.py       # Bộ đệm checkpoint từng trang & xóa cache trang lẻ
│   ├── gemini_engine.py       # Đa luồng Gemini API, xoay tua key, kiểm tra key, chống tràn token
│   ├── image_cropper.py       # Cắt hình Contour Auto-Snap & lọc bỏ hình rác/trắng
│   ├── image_preprocessor.py  # OpenCV 300 DPI: cắt viền đen scan, khử dấu mộc đỏ, tẩy nền CLAHE
│   ├── latex_exporter.py      # Xuất mã nguồn LaTeX (.tex) chuẩn TeXmaker / Overleaf
│   ├── latex_formatter.py     # Chuẩn hóa sâu cú pháp Toán học & đơn vị tiếng Việt
│   ├── mcmix_formatter.py     # Định dạng trộn đề McMix / SmartTest & bóc bảng đáp án
│   ├── omml_converter.py      # Chuyển LaTeX -> Word OMML (Office XSLT + Fallback mathml2omml)
│   ├── pdf_processor.py       # Phân loại PDF Scan/Vector, render 300 DPI & chia nhỏ sách lớn
│   └── word_builder.py        # Dựng file Word (.docx), bố cục trắc nghiệm & chế độ tiết kiệm giấy
├── gui/
│   ├── main_window.py         # Giao diện chính, đối chiếu trực tiếp, sửa chữ/quét lại từng trang
│   ├── review_dialog.py       # Cửa sổ duyệt hình vẽ, chuyển đổi ảnh gốc <-> hình AI vẽ lại
│   ├── crop_editor_dialog.py  # Công cụ kéo chuột tinh chỉnh khung cắt hình trên trang gốc
│   └── log_viewer.py          # Bảng nhật ký thời gian thực (Dark Console Log)
├── app.py                     # Điểm khởi chạy ứng dụng & chế độ vẽ hình ngầm (--render-figure)
├── converter_pipeline.py      # Chế độ chạy qua dòng lệnh (CLI)
├── CHAY_TOOL_GIAO_DIEN.bat    # Chạy 1-click & tự động cài đặt môi trường cho máy mới
├── CHAY_TOOL_DEBUG_CONSOLE.bat# Chạy kèm cửa sổ Console để theo dõi log kỹ thuật
├── DONG_GOI_PORTABLE_EXE.bat  # Đóng gói ra thư mục Portable (.exe) mang sang máy không có Python
├── config.example.json        # Cấu hình mẫu sạch (không chứa API Key cá nhân)
├── requirements.txt           # Danh sách thư viện Desktop tối giản
├── HDSD.md                    # Cẩm nang hướng dẫn sử dụng nhanh cho giáo viên
└── README.md                  # Tài liệu tổng quan & hướng dẫn triển khai sang máy mới
```

---

## 🔒 LƯU Ý BẢO MẬT KHI PUSH LÊN GITHUB
- File `config.json` (chứa API Keys thật trên máy của bạn) đã được khóa cứng trong `.gitignore` — **tuyệt đối không bị đẩy lên GitHub**.
- Khi đóng gói bằng `DONG_GOI_PORTABLE_EXE.bat`, hệ thống cũng tự động dùng `config.example.json` sạch để gói `.exe` chia sẻ cho người khác không làm lộ key của bạn.
