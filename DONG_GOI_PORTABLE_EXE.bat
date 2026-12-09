@echo off
chcp 65001 >nul
setlocal EnableExtensions
title ĐÓNG GÓI MATHSCANTOWORD THÀNH BẢN PORTABLE (.EXE)
cd /d "%~dp0"

echo ===============================================================================
echo   ĐÓNG GÓI MATHSCANTOWORD THÀNH BẢN CHẠY TRỰC TIẾP (PORTABLE STANDALONE .EXE)
echo ===============================================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [X] Chưa có môi trường .venv. Vui lòng chạy file CHAY_TOOL_GIAO_DIEN.bat trước!
    pause
    exit /b 1
)

echo [*] Đang đồng bộ thư viện chuẩn Desktop và PyInstaller...
.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo [X] Không thể cài đặt PyInstaller hoặc thư viện phụ thuộc!
    pause
    exit /b 1
)

echo.
echo [*] Bắt đầu đóng gói ứng dụng thành thư mục Portable độc lập (khoảng 1 - 2 phút)...
.venv\Scripts\pyinstaller.exe --name "MathScanToWord" ^
    --windowed ^
    --noconfirm ^
    --clean ^
    --collect-submodules core ^
    --collect-submodules gui ^
    --collect-data docx ^
    --collect-data latex2mathml ^
    --hidden-import mathml2omml ^
    --hidden-import PIL._tkinter_finder ^
    --exclude-module tkinter ^
    --add-data "config.example.json;." ^
    --add-data "README.md;." ^
    --add-data "HDSD.md;." ^
    app.py

if errorlevel 1 (
    echo.
    echo [X] Đóng gói thất bại! Vui lòng kiểm tra thông báo lỗi phía trên.
    pause
    exit /b 1
)

echo [*] Đang hoàn thiện cấu trúc thư mục Portable sạch (không kèm API Key cá nhân)...
copy /Y config.example.json "dist\MathScanToWord\config.json" >nul
copy /Y HDSD.md "dist\MathScanToWord\HDSD.md" >nul
copy /Y README.md "dist\MathScanToWord\README.md" >nul
if not exist "dist\MathScanToWord\output" mkdir "dist\MathScanToWord\output"

echo.
echo ===============================================================================
echo   [V] ĐÓNG GÓI THÀNH CÔNG 100%%!
echo.
echo   Thư mục Portable nằm tại: dist\MathScanToWord\
echo   - Nén thư mục dist\MathScanToWord\ thành file .zip hoặc chép vào USB.
echo   - Mang sang BẤT KỲ máy Windows nào (chưa cài Python, chưa cài Office) đều
echo     nhấp đúp chạy được ngay file MathScanToWord.exe!
echo   - Mẹo chuyển Key: Ở máy hiện tại bấm "Xuất Keys ra file (.json)", mang sang
echo     máy mới bấm "Nhập Keys từ file (.json)" là chạy y hệt máy gốc trong 3 giây!
echo ===============================================================================
echo.
pause
