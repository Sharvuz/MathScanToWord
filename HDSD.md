# HƯỚNG DẪN SỬ DỤNG NHANH — MATHSCANTOWORD DESKTOP

Công cụ chuyên dụng chuyển đổi **PDF Scan / Ảnh chụp đề thi, sách Toán – KHTN** sang **Microsoft Word (`.docx`)** với công thức chuẩn **Word Equation (OMML) & MathType**, tự động làm sạch vết photocopy, khử dấu mộc đỏ và vẽ lại hình học 300 DPI.

---

## 🚀 1. KHỞI CHẠY LẦN ĐẦU (TRÊN MÁY HIỆN TẠI HOẶC MÁY MỚI)

* **Nếu bạn dùng bản mã nguồn (tải từ GitHub)**:
  - Nhấp đúp chuột vào file **`CHAY_TOOL_GIAO_DIEN.bat`**.
  - Ở máy mới lần đầu mở, phần mềm sẽ tự động tạo môi trường `.venv` và cài đầy đủ thư viện trong 1–2 phút rồi mở giao diện.
* **Nếu bạn dùng bản Portable không cần cài Python (`dist\MathScanToWord\`)**:
  - Giải nén thư mục `MathScanToWord` ra ổ đĩa bất kỳ và nhấp đúp **`MathScanToWord.exe`**.

---

## 🔑 2. CÀI ĐẶT & CHUYỂN NHANH DANH SÁCH API KEYS

1. Mở tab **`⚙ Quản lý API Keys`** (hoặc bấm nút vàng **`🔑 Bc 1: Cấu hình API Keys`** ở góc trên).
2. Thêm Gemini API Keys theo 1 trong 3 cách:
   - **Nhập file cấu hình từ máy cũ (Nhanh nhất - 3 giây)**: Bấm **`📥 Nhập Keys từ file (.json)`** và chọn file backup bạn đã xuất từ máy chính.
   - **Dán hàng loạt nhiều Keys**: Copy nhiều dòng API Key rồi bấm **`📋 Dán nhiều Keys`**.
   - **Nhập từng Key**: Dán vào ô trống và bấm **`➕ Thêm Key`**.
3. Bấm **`🩺 Kiểm tra tất cả Keys`** để xác nhận các Key đều báo **`✅ Hợp lệ`**.
4. Đặt **Số luồng chạy song song (Multi-Workers)** bằng số lượng Key bạn có (ví dụ: 4–6 luồng khi có 6–7 Keys) rồi bấm **`💾 LƯU CẤU HÌNH VÀO FILE`**.

> 💡 **Mẹo khi mang sang máy khác**: Bấm **`📤 Xuất Keys ra file (.json)`** để lưu toàn bộ Key ra 1 file nhỏ mang theo USB/Zalo nạp vào máy mới mà không cần gõ lại.

---

## 📖 3. QUY TRÌNH CHUYỂN PDF SCAN SANG WORD ĐẸP NHẤT

1. **Bước 1 — Chọn tài liệu**:
   - Kéo thả 1 hoặc **nhiều file PDF / Ảnh** cùng lúc vào khung nét đứt màu xanh tại tab **`📄 Ảnh, PDF -> WORD`**.
   - Nếu sách scan quá dày (150 – 400 trang), bạn có thể qua tab **`✂ Chia nhỏ PDF`** cắt thành từng phần 30 trang hoặc nhập dải trang cần làm tại ô **`Chọn dải trang`** (ví dụ: `1-15, 20, 25-30`).
2. **Bước 2 — Chọn chế độ làm sạch & dàn trang**:
   - Tích chọn **`Tẩy trắng nền, khử bóng đen & xoay thẳng trang 300 DPI`** và **`🧹 Khử con dấu mộc đỏ trường học & cắt viền đen máy photocopy`** khi xử lý đề scan/photocopy.
   - Tích chọn **`🌿 Fit trang tối ưu tiết kiệm giấy`** nếu muốn đề nén gọn gàng lề 0.7cm, chữ 11pt liên tục; hoặc chọn **`Trang trí Word chuẩn Bộ GD`** nếu muốn chữ Times New Roman 13pt, lề 2cm chuẩn văn bản.
3. **Bước 3 — Bắt đầu chuyển đổi**:
   - Bấm nút đỏ **`🚀 GỬI YÊU CẦU XỬ LÝ (CHUYỂN SANG WORD)`**.
   - Trang nào xong sẽ hiện ngay trên **khung đối chiếu song song** (bên trái là ảnh scan đã làm sạch, bên phải là văn bản & công thức).
4. **Bước 4 — Rà soát, sửa nhanh & duyệt hình vẽ**:
   - Nếu 1 trang bất kỳ bị mờ hoặc nhận diện sót: Chọn trang đó bằng nút `◀ / ▶` rồi bấm **`🔄 Quét lại trang này`**.
   - Nếu muốn sửa nhanh vài chữ/công thức: Sửa trực tiếp ngay tại khung văn bản bên phải rồi bấm **`💾 Lưu sửa chữ & Xuất lại Word`** (tạo lại file Word tức thì trong 1 giây!).
   - Nếu bài có hình vẽ: Bấm **`🖼 Xem lại & chỉnh hình ảnh`** để kiểm tra, kéo lại khung cắt hoặc chuyển đổi linh hoạt giữa **Ảnh gốc** và **Hình Vector AI vẽ lại**.
5. **Bước 5 — Mở file Word**:
   - Bấm **`📄 Mở file Word`** (hoặc **`📂 Mở thư mục kết quả`** -> thư mục `output/`). Toàn bộ công thức đã ở dạng Equation gốc chỉnh sửa được ngay!
