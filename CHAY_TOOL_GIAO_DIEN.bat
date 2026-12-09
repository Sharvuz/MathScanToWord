@echo off
chcp 65001 >nul
setlocal EnableExtensions
title CHUYỂN PDF SCAN / ẢNH SÁCH TOÁN SANG WORD MATHTYPE
cd /d "%~dp0"

echo ===============================================================================
echo   MATHSCANTOWORD - CHUYỂN PDF SCAN / ẢNH SÁCH TOÁN - KHTN SANG WORD MATHTYPE
echo ===============================================================================
echo.

REM 1. Kiểm tra môi trường ảo .venv đã có sẵn chưa
if exist ".venv\Scripts\python.exe" goto VERIFY_DEPS

echo ===============================================================================
echo   PHÁT HIỆN LẦN ĐẦU KHỞI CHẠY TRÊN MÁY TÍNH MỚI!
echo   Đang tự động thiết lập môi trường ảo (.venv) và cài đặt thư viện...
echo ===============================================================================
echo.

REM 2. Tìm Python 3.10 - 3.13 trên hệ thống
set "PY_CMD="

py -3.12 --version >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3.12"
    goto FOUND_PYTHON
)

py -3.11 --version >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3.11"
    goto FOUND_PYTHON
)

py -3 --version >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3"
    goto FOUND_PYTHON
)

python --version >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=python"
    goto FOUND_PYTHON
)

REM Máy mới chưa có Python -> Hỗ trợ tự động cài qua winget
echo [!] Máy tính này chưa cài đặt Python!
where winget >nul 2>&1
if not errorlevel 1 (
    echo.
    set /p INSTALL_PY="Bạn có muốn hệ thống TỰ ĐỘNG tải và cài Python 3.12 ngay bây giờ không? (Y/N): "
    if /I "%INSTALL_PY%"=="Y" (
        echo [*] Đang tự động cài đặt Python 3.12 qua Windows Winget...
        winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
        echo.
        echo [V] Sau khi cài xong Python, vui lòng ĐÓNG cửa sổ này và nhấp đúp lại CHAY_TOOL_GIAO_DIEN.bat!
        pause
        exit /b 0
    )
)

echo.
echo ===============================================================================
echo [X] HƯỚNG DẪN CÀI PYTHON THỦ CÔNG (CHỈ MẤT 1 PHÚT):
echo   1. Tải Python 3.12 tại: https://www.python.org/downloads/
echo   2. QUAN TRỌNG: Tích vào ô [v] "Add python.exe to PATH" ở màn hình đầu tiên!
echo   3. Cài xong, nhấp đúp lại vào file CHAY_TOOL_GIAO_DIEN.bat này.
echo   (Hoặc dùng bản Portable MathScanToWord.exe để không cần cài Python!)
echo ===============================================================================
echo.
pause
exit /b 1

:FOUND_PYTHON
echo [*] Đã tìm thấy Python (%PY_CMD%). Đang khởi tạo môi trường ảo .venv...
%PY_CMD% -m venv .venv
if errorlevel 1 (
    echo.
    echo [X] Không thể tạo môi trường ảo .venv. Hãy đảm bảo thư mục hiện tại có quyền ghi!
    pause
    exit /b 1
)

:INSTALL_DEPS
echo [*] Đang cài đặt bộ thư viện Desktop gọn nhẹ (PyQt6, PyMuPDF, OpenCV, python-docx...)...
echo [*] (Chỉ cài đặt 1 lần duy nhất cho máy mới, vui lòng chờ 1 - 2 phút)...
echo.
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [X] Có lỗi khi tải thư viện! Vui lòng kiểm tra kết nối Internet và thử lại.
    pause
    exit /b 1
)
goto CHECK_CONFIG

:VERIFY_DEPS
REM Kiểm tra nhanh các thư viện cốt lõi đã đủ chưa (nếu thiếu tự động cài bù)
.venv\Scripts\python.exe -c "import PyQt6, fitz, cv2, matplotlib, docx, latex2mathml, mathml2omml, requests" >nul 2>&1
if errorlevel 1 (
    echo [*] Phát hiện thiếu thư viện mới cập nhật, đang tự động đồng bộ...
    goto INSTALL_DEPS
)

:CHECK_CONFIG
if not exist "config.json" (
    if exist "config.example.json" (
        copy /Y config.example.json config.json >nul 2>&1
    )
)

:LAUNCH
echo [*] Đang khởi động giao diện MathScanToWord...
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" app.py
) else (
    start "" ".venv\Scripts\python.exe" app.py
)

exit /b 0
