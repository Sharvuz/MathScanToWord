import sys
import os
import traceback
import multiprocessing

from core.app_paths import APP_DIR, app_path


def _ensure_std_streams():
    """Đảm bảo sys.stdout / sys.stderr không bị None khi đóng gói PyInstaller --windowed."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _safe_err_write(msg: str):
    if sys.stderr is not None:
        try:
            sys.stderr.write(msg)
            sys.stderr.flush()
        except Exception:
            pass


def _run_figure_script_mode(script_path: str) -> int:
    """Chế độ tiến trình con ẩn chuyên chạy mã vẽ hình học Matplotlib cho bản Portable .EXE."""
    try:
        if not os.path.exists(script_path):
            _safe_err_write(f"Không tìm thấy script vẽ hình: {script_path}\n")
            return 2

        with open(script_path, "r", encoding="utf-8") as f:
            code = f.read()

        from core.ai_figure_artist import AIGeometryArtist
        is_safe, reason = AIGeometryArtist._is_code_safe(code)
        if not is_safe:
            _safe_err_write(f"Script bị từ chối thực thi: {reason}\n")
            return 3

        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.show = lambda *args, **kwargs: None

        isolated_globals = {"__name__": "__main__", "__file__": script_path}
        exec(compile(code, script_path, "exec"), isolated_globals)
        plt.close("all")
        return 0
    except Exception:
        _safe_err_write(traceback.format_exc())
        return 1


def _run_self_test_mode() -> int:
    """Kiểm tra toàn bộ thư viện và tài nguyên đóng gói bên trong file .EXE."""
    try:
        import tempfile
        import numpy as np
        import cv2
        import pymupdf as fitz
        from PIL import Image
        import matplotlib
        matplotlib.use("Agg")
        from core.image_preprocessor import ImagePreprocessor
        from core.pdf_processor import PDFProcessor
        from core.omml_converter import OMMLConverter
        from core.word_builder import WordBuilder
        import gui.main_window  # noqa: F401

        im = Image.fromarray(np.full((300, 300, 3), 245, dtype=np.uint8))
        out_im, _ = ImagePreprocessor.enhance_page(im)
        assert out_im.size == (300, 300)

        OMMLConverter._xslt_found = False
        omml_node = OMMLConverter.latex_to_omml(r"\frac{\sqrt{x^2+1}}{2}")
        assert omml_node is not None

        wb = WordBuilder(compact_paper_saver=True)
        wb.add_page_content(1, "Câu 1. Tính $I = \\dfrac{\\sqrt{x^2+1}}{2}$.", {})
        tmp_docx = os.path.join(tempfile.gettempdir(), "mathscantoword_selftest.docx")
        wb.save(tmp_docx)
        assert os.path.exists(tmp_docx) and os.path.getsize(tmp_docx) > 1500
        os.remove(tmp_docx)
        return 0
    except Exception:
        _safe_err_write(traceback.format_exc())
        return 1


def main():
    multiprocessing.freeze_support()

    # 1. Xử lý cờ tiến trình con vẽ hình (trước khi gán devnull để subprocess cha đọc được stderr nếu có pipe)
    if len(sys.argv) >= 3 and sys.argv[1] == "--render-figure":
        _ensure_std_streams()
        sys.exit(_run_figure_script_mode(sys.argv[2]))

    # 2. Chế độ tự kiểm tra toàn vẹn gói .EXE
    if len(sys.argv) >= 2 and sys.argv[1] == "--self-test":
        _ensure_std_streams()
        sys.exit(_run_self_test_mode())

    _ensure_std_streams()

    try:
        os.chdir(APP_DIR)

        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtCore import Qt
        from gui.theme import apply_enterprise_theme
        from gui.main_window import MainWindow

        # Enable high DPI scaling
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        app = QApplication(sys.argv)
        apply_enterprise_theme(app)

        window = MainWindow()
        window.show()

        sys.exit(app.exec())
    except Exception as e:
        err_msg = traceback.format_exc()
        log_file = app_path("startup_error.log")
        try:
            with open(log_file, "w", encoding="utf-8") as f:
                f.write(err_msg)
        except Exception:
            pass

        # Hiển thị thông báo lỗi trực tiếp trên màn hình Windows
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                0,
                f"Không thể khởi động MathScanToWord:\n\n{str(e)}\n\nChi tiết lỗi đã được lưu vào:\n{log_file}",
                "Lỗi Khởi Động Ứng Dụng",
                0x10  # MB_ICONERROR
            )
        except Exception:
            _safe_err_write(f"LỖI KHỞI ĐỘNG:\n{err_msg}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
