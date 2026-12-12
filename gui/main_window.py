import os
import json
import time
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any, Optional, Tuple

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QTabWidget, QLabel,
    QLineEdit, QPushButton, QFileDialog, QCheckBox, QTextEdit, QProgressBar,
    QMessageBox, QGroupBox, QSpinBox, QComboBox, QListWidget, QListWidgetItem,
    QSplitter, QRadioButton, QButtonGroup, QFrame, QScrollArea, QApplication
)
from PyQt6.QtGui import QIcon, QFont, QColor, QDragEnterEvent, QDropEvent, QPixmap, QDesktopServices
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QUrl

from core.app_paths import app_path, resource_path, is_valid_api_key_format
from core.cache_manager import CacheManager
from core.pdf_processor import PDFProcessor
from core.gemini_engine import GeminiEngine
from core.image_cropper import ImageCropper
from core.latex_formatter import LatexFormatter
from core.word_builder import WordBuilder
from gui.log_viewer import LogViewer
from gui.review_dialog import ReviewDialog

CONFIG_FILE = app_path("config.json")


class KeyTestWorker(QThread):
    result_signal = pyqtSignal(list)

    def __init__(self, api_keys: List[str], model: str):
        super().__init__()
        self.api_keys = list(api_keys)
        self.model = model

    def run(self):
        results = [None] * len(self.api_keys)

        def _check_one(idx: int, key: str):
            ok, detail = GeminiEngine.test_api_key(key, model=self.model)
            return idx, key, ok, detail

        with ThreadPoolExecutor(max_workers=min(6, max(1, len(self.api_keys)))) as ex:
            futs = [ex.submit(_check_one, idx, k) for idx, k in enumerate(self.api_keys)]
            for fut in as_completed(futs):
                idx, key, ok, detail = fut.result()
                results[idx] = (idx + 1, key, ok, detail)

        self.result_signal.emit(results)


class OCRWorker(QThread):
    log_signal = pyqtSignal(str, str)
    progress_signal = pyqtSignal(int, int, str)
    page_completed_signal = pyqtSignal(int, str, list)
    finished_signal = pyqtSignal(str, str, list, list, dict)
    error_signal = pyqtSignal(str)

    def __init__(
        self,
        file_path: str,
        pages_to_process: List[int],
        config: Dict[str, Any],
        cache_manager: CacheManager
    ):
        super().__init__()
        self.file_path = file_path
        self.pages_to_process = pages_to_process
        self.config = config
        self.api_keys = config.get("api_keys", [])
        self.model = config.get("model", "gemini-3-flash-preview")
        self.figure_model = config.get("figure_model") or "gemini-4-hydrogen"
        self.cache_manager = cache_manager
        self.is_running = True

    def stop(self):
        self.is_running = False

    def run(self):
        try:
            doc_dir = self.cache_manager.get_document_cache_dir(self.file_path)
            api_keys = self.config.get("api_keys", [])
            model = self.config.get("model", "gemini-3-flash-preview")
            threshold = float(self.config.get("slow_threshold_seconds", 35.0))
            opts = self.config.get("options", {})
            
            configured_workers = int(self.config.get("concurrent_workers", len(api_keys) or 3))
            num_workers = max(1, min(len(api_keys) if api_keys else 1, configured_workers))
            total_pages = len(self.pages_to_process)
            num_workers = min(num_workers, total_pages)

            engine = GeminiEngine(
                api_keys=api_keys,
                model=model,
                slow_threshold_seconds=threshold,
                log_callback=lambda msg, lvl: self.log_signal.emit(msg, lvl)
            )

            self.log_signal.emit(
                f"🚀 Khởi động xử lý {total_pages} trang với {num_workers} luồng song song (Streaming Render & OCR x{num_workers})...",
                "info"
            )

            # 1. Xử lý cuốn chiếu song song (Render + OpenCV + Gemini Vision) trên ThreadPoolExecutor
            completed_lock = threading.Lock()
            completed_count = 0
            page_results = {}

            def process_single_page(p_num: int, worker_idx: int):
                if not self.is_running:
                    return p_num, None

                page_img_path = os.path.join(doc_dir, f"page_{p_num:04d}.png")

                # Check cache first
                cached_data = self.cache_manager.get_page_result(doc_dir, p_num)
                if cached_data:
                    if not os.path.exists(page_img_path):
                        PDFProcessor.render_page_to_image(
                            self.file_path,
                            p_num,
                            dpi=250,
                            save_path=page_img_path,
                            enhance=opts.get("enhance_scans", True),
                            remove_stamps=opts.get("remove_stamps", True)
                        )
                    self.log_signal.emit(f"Trang {p_num} đã có trong bộ đệm (cache), tải kết quả...", "info")
                    p_text = cached_data.get("markdown", "")
                    p_figs = cached_data.get("figures", [])
                    for f in p_figs:
                        f["page_num"] = p_num
                        f["page_image_path"] = page_img_path
                        if "is_blank" not in f:
                            is_b, r_reason = ImageCropper.is_blank_or_noise(f.get("cropped_path", ""))
                            f["is_blank"] = is_b
                            f["reject_reason"] = r_reason
                            f["selected"] = not is_b
                        elif "selected" not in f:
                            f["selected"] = not f.get("is_blank", False)

                        # Tự động nạp hoặc bổ sung vẽ lại hình nếu bản cache trước đó chưa kịp vẽ (chỉ vẽ khi hình chưa nét đẹp sẵn)
                        if not f.get("is_blank", False) and opts.get("ai_geometry_redraw", True):
                            fig_id_c = f.get("id", "HINH_1")
                            cand_redraw = os.path.join(doc_dir, f"page_{p_num:04d}_{fig_id_c}_ai_redraw.png")
                            if os.path.exists(cand_redraw):
                                f["redraw_path"] = cand_redraw
                                f["cropped_path"] = cand_redraw
                            elif not f.get("redraw_path") and not f.get("skip_redraw_checked"):
                                desc = f.get("description", "")
                                from core.ai_figure_artist import AIGeometryArtist
                                local_ctx = AIGeometryArtist.extract_local_figure_context(p_text, fig_id_c)
                                src_fig_path = f.get("original_path") or f.get("cropped_path")
                                need_rd, rd_reason = AIGeometryArtist.should_redraw_figure(
                                    src_fig_path, description=desc, context_text=local_ctx
                                )
                                f["skip_redraw_checked"] = True
                                if need_rd:
                                    self.log_signal.emit(f"[Trang {p_num}] ✨ Đang bổ sung vẽ lại hình [{fig_id_c}] từ cache...", "info")
                                    rd_res = AIGeometryArtist.redraw_figure(
                                        image_path=src_fig_path,
                                        output_path=cand_redraw,
                                        api_keys=self.api_keys,
                                        model=self.figure_model,
                                        description=desc,
                                        context_text=local_ctx,
                                        timeout_seconds=45,
                                        preferred_key_idx=worker_idx
                                    )
                                    if rd_res and os.path.exists(rd_res):
                                        f["redraw_path"] = rd_res
                                        f["cropped_path"] = rd_res
                                        self.log_signal.emit(f"[Trang {p_num}] ✅ Đã bổ sung vẽ lại hình [{fig_id_c}] thành công!", "success")
                                else:
                                    self.log_signal.emit(f"[Trang {p_num}] 💎 [{fig_id_c}] {rd_reason}.", "info")
                else:
                    if not os.path.exists(page_img_path):
                        if opts.get("enhance_scans", True):
                            self.log_signal.emit(f"[Trang {p_num}] Đang kết xuất 300 DPI, khử dấu/viền đen & làm nét trang scan...", "info")
                        page_img = PDFProcessor.render_page_to_image(
                            self.file_path,
                            p_num,
                            dpi=250,
                            save_path=page_img_path,
                            enhance=opts.get("enhance_scans", True),
                            remove_stamps=opts.get("remove_stamps", True)
                        )
                    else:
                        from PIL import Image
                        with Image.open(page_img_path) as raw_page_im:
                            page_img = raw_page_im.convert("RGB")

                    # Check for 2-column layout (Sách scan / Đề thi in 2 cột)
                    is_2col = False
                    split_x = None
                    if opts.get("auto_detect_columns", True):
                        from core.image_preprocessor import ImagePreprocessor
                        cv_page = ImagePreprocessor.pil_to_cv2(page_img)
                        is_2col, split_x = ImagePreprocessor.detect_two_column_layout(cv_page)

                    if is_2col and split_x:
                        self.log_signal.emit(
                            f"[Trang {p_num}] 📖 Phát hiện bố cục 2 cột (vách ngăn x={split_x}). Đang bóc tách Cột trái -> Cột phải...",
                            "info"
                        )
                        col_l, col_r, split_x = ImagePreprocessor.split_two_columns(page_img, split_x)
                        resp_l = engine.process_page_image(col_l, p_num, preferred_key_idx=worker_idx)
                        resp_r = engine.process_page_image(col_r, p_num, preferred_key_idx=worker_idx)

                        md_l = resp_l.get("markdown", "").strip()
                        md_r = resp_r.get("markdown", "").strip()
                        figs_l = resp_l.get("figures", [])
                        figs_r = resp_r.get("figures", [])

                        # Map bounding boxes from columns to full page (0..1000)
                        w_full, h_full = page_img.size
                        w_l = split_x + 10
                        x_r_start = max(0, split_x - 10)
                        w_r = w_full - x_r_start

                        raw_figs = []
                        for fig in figs_l:
                            ymin, xmin, ymax, xmax = fig.get("box_2d", [0, 0, 1000, 1000])
                            xmin_mapped = int((xmin / 1000.0) * w_l / w_full * 1000)
                            xmax_mapped = int((xmax / 1000.0) * w_l / w_full * 1000)
                            fig["box_2d"] = [ymin, max(0, xmin_mapped), ymax, min(1000, xmax_mapped)]
                            raw_figs.append(fig)

                        l_count = len(figs_l)
                        for r_idx, fig in enumerate(figs_r, 1):
                            old_id = fig.get("id", f"HINH_{r_idx}")
                            new_id = f"HINH_{l_count + r_idx}"
                            fig["id"] = new_id
                            md_r = md_r.replace(f"[{old_id}]", f"[{new_id}]")
                            ymin, xmin, ymax, xmax = fig.get("box_2d", [0, 0, 1000, 1000])
                            xmin_px = x_r_start + (xmin / 1000.0) * w_r
                            xmax_px = x_r_start + (xmax / 1000.0) * w_r
                            xmin_mapped = int((xmin_px / w_full) * 1000)
                            xmax_mapped = int((xmax_px / w_full) * 1000)
                            fig["box_2d"] = [ymin, max(0, xmin_mapped), ymax, min(1000, xmax_mapped)]
                            raw_figs.append(fig)

                        p_text = f"{md_l}\n\n{md_r}" if md_l and md_r else (md_l or md_r)
                    else:
                        # Gửi tới Gemini với API Key ưu tiên theo luồng (Key Affinity)
                        resp_data = engine.process_page_image(page_img, p_num, preferred_key_idx=worker_idx)
                        p_text = resp_data.get("markdown", "")
                        raw_figs = resp_data.get("figures", [])

                    # Cắt các hình minh họa được phát hiện & chỉ dùng AI vẽ lại khi hình gốc chưa rõ nét đẹp sẵn
                    p_figs = []
                    if opts.get("detect_and_insert_images", True):
                        from core.ai_figure_artist import AIGeometryArtist
                        redraw_jobs = []
                        for f_idx, fig in enumerate(raw_figs, 1):
                            fig_id = fig.get("id", f"HINH_{f_idx}")
                            box = fig.get("box_2d", [0, 0, 1000, 1000])
                            crop_filename = f"page_{p_num:04d}_{fig_id}.png"
                            crop_path = os.path.join(doc_dir, crop_filename)

                            # Cắt thô trước để đo chính xác độ sắc nét gốc, sau đó mới làm sạch nền giấy cho hình cắt
                            crop_path, refined_box = ImageCropper.crop_figure(
                                page_img, box, crop_path, auto_refine=True, polish=False
                            )
                            raw_crisp_eval = AIGeometryArtist.is_figure_already_crisp(crop_path)
                            ImageCropper.polish_cropped_figure(crop_path)

                            is_blank, reject_reason = ImageCropper.is_blank_or_noise(crop_path)
                            if is_blank:
                                self.log_signal.emit(f"[Trang {p_num}] 🗑 Đã lọc hình rác/trắng [{fig_id}] ({reject_reason})", "warning")

                            desc = fig.get("description", "")
                            local_ctx = AIGeometryArtist.extract_local_figure_context(p_text, fig_id)

                            fig_item = {
                                "id": fig_id,
                                "page_num": p_num,
                                "page_image_path": page_img_path,
                                "box_2d": refined_box,
                                "cropped_path": crop_path,
                                "original_path": crop_path,
                                "redraw_path": None,
                                "description": desc,
                                "context_text": local_ctx,
                                "display_num": 0,
                                "selected": not is_blank,
                                "is_blank": is_blank,
                                "reject_reason": reject_reason,
                                "skip_redraw_checked": True
                            }
                            p_figs.append(fig_item)

                            if not is_blank and opts.get("ai_geometry_redraw", True):
                                need_redraw, gate_reason = AIGeometryArtist.should_redraw_figure(
                                    crop_path,
                                    description=desc,
                                    context_text=local_ctx,
                                    raw_unpolished_is_crisp=raw_crisp_eval
                                )
                                if need_redraw:
                                    redraw_jobs.append((f_idx, fig_item, crop_path, desc, local_ctx))
                                else:
                                    self.log_signal.emit(f"[Trang {p_num}] 💎 [{fig_id}] {gate_reason}.", "info")

                        if redraw_jobs:
                            def _redraw_one(job):
                                f_idx_j, f_item_j, src_path_j, desc_j, ctx_j = job
                                fig_id_j = f_item_j["id"]
                                self.log_signal.emit(f"[Trang {p_num}] ✨ Đang dùng AI ({self.figure_model}) vẽ lại hình học [{fig_id_j}]...", "info")
                                target_redraw = os.path.join(doc_dir, f"page_{p_num:04d}_{fig_id_j}_ai_redraw.png")
                                rd_res = AIGeometryArtist.redraw_figure(
                                    image_path=src_path_j,
                                    output_path=target_redraw,
                                    api_keys=self.api_keys,
                                    model=self.figure_model,
                                    description=desc_j,
                                    context_text=ctx_j,
                                    timeout_seconds=45,
                                    preferred_key_idx=worker_idx + f_idx_j - 1
                                )
                                if rd_res and os.path.exists(rd_res):
                                    f_item_j["redraw_path"] = rd_res
                                    f_item_j["cropped_path"] = rd_res
                                    self.log_signal.emit(f"[Trang {p_num}] ✅ Đã vẽ lại hình học [{fig_id_j}] thành công (vector 300 DPI)!", "success")
                                else:
                                    self.log_signal.emit(f"[Trang {p_num}] ℹ️ Giữ nguyên ảnh cắt đã làm sạch cho [{fig_id_j}].", "info")

                            fig_workers = min(3, len(redraw_jobs), max(1, len(self.api_keys)))
                            with ThreadPoolExecutor(max_workers=fig_workers) as fig_ex:
                                list(fig_ex.map(_redraw_one, redraw_jobs))

                    # Lưu cache trang
                    self.cache_manager.save_page_result(doc_dir, p_num, {
                        "markdown": p_text,
                        "figures": p_figs
                    })

                # Chuẩn hóa công thức Toán LaTeX
                if opts.get("normalize_gemini", True):
                    p_text = LatexFormatter.clean_and_normalize(
                        p_text,
                        fix_vietnamese_math=opts.get("vietnamese_in_math", True),
                        fix_decimals=True
                    )

                return p_num, (p_text, p_figs)

            with ThreadPoolExecutor(max_workers=num_workers) as executor:
                future_to_page = {}
                for idx, p_num in enumerate(self.pages_to_process):
                    worker_idx = idx % len(api_keys) if api_keys else 0
                    fut = executor.submit(process_single_page, p_num, worker_idx)
                    future_to_page[fut] = p_num

                for future in as_completed(future_to_page):
                    if not self.is_running:
                        self.log_signal.emit("Tiến trình đã bị dừng bởi người dùng.", "warning")
                        executor.shutdown(wait=False, cancel_futures=True)
                        return

                    failed_p_num = future_to_page[future]
                    try:
                        p_num, res = future.result()
                        if res is None:
                            continue
                        p_text, p_figs = res
                        page_results[p_num] = (p_text, p_figs)

                        with completed_lock:
                            completed_count += 1
                            curr_done = completed_count

                        self.progress_signal.emit(
                            curr_done,
                            total_pages,
                            f"Đã hoàn thành trang {p_num} ({curr_done}/{total_pages})..."
                        )
                        self.page_completed_signal.emit(p_num, p_text, p_figs)

                    except Exception as page_err:
                        if total_pages == 1:
                            self.log_signal.emit(f"Lỗi khi xử lý trang {failed_p_num}: {str(page_err)}", "error")
                            raise page_err
                        # Cô lập lỗi từng trang: không làm mất các trang khác trong file lớn
                        placeholder_md = (
                            f"**[⚠️ TRANG {failed_p_num} CHƯA NHẬN DIỆN ĐƯỢC ({str(page_err)}) — "
                            f"HÃY CHỌN TRANG NÀY VÀ BẤM NÚT '🔄 Quét lại trang này']**"
                        )
                        page_results[failed_p_num] = (placeholder_md, [])
                        with completed_lock:
                            completed_count += 1
                            curr_done = completed_count
                        self.log_signal.emit(
                            f"⚠️ Trang {failed_p_num} gặp sự cố ({str(page_err)}). Đã cô lập lỗi để tiếp tục xuất các trang còn lại!",
                            "error"
                        )
                        self.progress_signal.emit(
                            curr_done,
                            total_pages,
                            f"Trang {failed_p_num} lỗi - tiếp tục ({curr_done}/{total_pages})..."
                        )
                        self.page_completed_signal.emit(failed_p_num, placeholder_md, [])

            if not self.is_running:
                return

            # 3. Tái cấu trúc kết quả theo đúng thứ tự trang 1..N
            all_markdown = []
            all_figures = []
            per_page_image_maps = {}

            for p_num in self.pages_to_process:
                if p_num not in page_results:
                    continue
                p_text, p_figs = page_results[p_num]
                all_markdown.append(p_text)
                per_page_image_maps[p_num] = {}
                for fig in p_figs:
                    fig["display_num"] = len(all_figures) + 1
                    all_figures.append(fig)
                    if fig.get("selected", True):
                        per_page_image_maps[p_num][fig["id"]] = fig["cropped_path"]

            # Áp dụng chuẩn hóa McMix / SmartTest nếu người dùng bật
            if opts.get("mcmix_compat", False):
                from core.mcmix_formatter import MCMixFormatter
                full_raw_text = "\n\n".join(all_markdown)
                answers = MCMixFormatter.extract_answer_key(full_raw_text)
                if answers:
                    ans_preview = ", ".join([f"{k}:{v}" for k, v in list(answers.items())[:8]])
                    self.log_signal.emit(f"🎯 Đã tự động bóc tách bảng đáp án ({len(answers)} câu: {ans_preview}...), đang gắn vào đề thi...", "success")
                formatted_markdown = []
                for p_text in all_markdown:
                    f_text = MCMixFormatter.format_mcmix(
                        p_text,
                        auto_tag=True,
                        underline_correct=True,
                        known_answers=answers
                    )
                    formatted_markdown.append(f_text)
                all_markdown = formatted_markdown

            # 4. Tạo tài liệu Word (.docx)
            full_text = "\n\n".join(all_markdown)
            docx_path = ""
            base_name = os.path.splitext(os.path.basename(self.file_path))[0]
            out_dir = app_path("output")
            os.makedirs(out_dir, exist_ok=True)

            if opts.get("create_word", True):
                docx_path = os.path.join(out_dir, f"{base_name}_Converted.docx")

                is_paper_saver = opts.get("compact_paper_saver", True)
                wb = WordBuilder(
                    font_name="Palatino Linotype" if is_paper_saver else "Times New Roman",
                    font_size_pt=11.0 if is_paper_saver else 13.0,
                    convert_to_omml=not opts.get("toggle_tex", False),
                    toggle_tex_mode=opts.get("toggle_tex", False),
                    format_multiple_choice=opts.get("format_multiple_choice", True),
                    smart_layout=opts.get("smart_layout", True),
                    compact_paper_saver=is_paper_saver
                )
                first_page = all_markdown[0].strip() if all_markdown else ""
                if not (first_page.startswith("|") or first_page.startswith("#")):
                    wb.add_header_title(f"TÀI LIỆU TOÁN HỌC: {base_name.upper()}")

                for idx, p_num in enumerate(self.pages_to_process):
                    p_text = all_markdown[idx]
                    wb.add_page_content(p_num, p_text, per_page_image_maps.get(p_num, {}))
                    # Chế độ Tiết kiệm giấy: Không ngắt trang cứng để các bài thi/câu hỏi chảy liên tục
                    if not is_paper_saver and idx < len(self.pages_to_process) - 1:
                        wb.doc.add_page_break()

                try:
                    wb.save(docx_path)
                except PermissionError:
                    docx_path = os.path.join(out_dir, f"{base_name}_Converted_{time.strftime('%H%M%S')}.docx")
                    wb.save(docx_path)

                self.log_signal.emit(f"Đã tạo file Word thành công tại: {docx_path}", "success")

            # 5. Xuất song song file LaTeX (.tex) cho TeXmaker / Overleaf
            tex_path = ""
            if opts.get("export_tex", False):
                from core.latex_exporter import LatexExporter
                tex_path = LatexExporter.export_to_tex(
                    base_name=base_name,
                    all_markdown_pages=all_markdown,
                    per_page_image_maps=per_page_image_maps,
                    output_dir=out_dir
                )
                self.log_signal.emit(f"Đã xuất file LaTeX (.tex) chuẩn TeXmaker / Overleaf: {tex_path}", "success")

            self.finished_signal.emit(docx_path, full_text, all_figures, all_markdown, per_page_image_maps)

        except Exception as e:
            self.error_signal.emit(str(e))
            self.log_signal.emit(f"Lỗi: {str(e)}", "error")



class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Chuyển PDF/Ảnh sang Word MathType & OMML")
        self.resize(1180, 820)
        self.setAcceptDrops(True)

        self.cache_manager = CacheManager()
        self.log_viewer = LogViewer(self)
        self.log_viewer.stop_requested.connect(self._stop_processing)

        self.current_figures = []
        self.last_docx_path = ""
        self.last_tex_path = ""
        self.last_file_path = ""
        self.last_markdown_pages = []
        self.last_pages_processed = []
        self.worker = None

        # Batch Processing Queue
        self.batch_queue = []
        self.batch_index = 0
        self.batch_completed = []

        # Side-by-Side Visual Diff Preview state
        self.processed_pages_data = {}  # {p_num: {"image_path": str, "markdown": str, "figures": list}}
        self.preview_page_list = []
        self.current_preview_page_idx = 0
        self.reocr_single_page_num: Optional[int] = None
        self.key_test_worker: Optional[KeyTestWorker] = None

        self._load_config()
        self._init_ui()

    def _load_config(self):
        example_cfg = resource_path("config.example.json")
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
            except Exception:
                self.config = {}
        elif os.path.exists(example_cfg):
            try:
                with open(example_cfg, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
            except Exception:
                self.config = {}
        else:
            self.config = {}

        # Lọc sạch mọi API Key mẫu giả ("YOUR_GEMINI_API_KEY_...") hoặc dòng rỗng
        raw_keys = self.config.get("api_keys", [])
        if isinstance(raw_keys, list):
            clean_keys = []
            for k in raw_keys:
                if isinstance(k, str) and is_valid_api_key_format(k) and k.strip() not in clean_keys:
                    clean_keys.append(k.strip())
            self.config["api_keys"] = clean_keys

    def _save_config(self):
        try:
            temp_file = f"{CONFIG_FILE}.tmp"
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            if os.path.exists(temp_file):
                os.replace(temp_file, CONFIG_FILE)
        except Exception as e:
            print(f"[Warning] Không thể lưu file cấu hình: {e}")

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(12, 10, 12, 10)
        main_layout.setSpacing(8)

        # Header Banner
        header = QLabel("CHUYỂN ẢNH / PDF SÁCH TOÁN - KHTN THÀNH WORD CÔNG THỨC MATHTYPE")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setStyleSheet("""
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #005a9e, stop:1 #0078d4);
            color: white;
            font-size: 15px;
            font-weight: bold;
            padding: 10px;
            border-radius: 6px;
        """)
        main_layout.addWidget(header)

        # Quick action links (Step 1, Step 2, HDSD, Log)
        links_layout = QHBoxLayout()
        links_layout.setSpacing(8)

        btn_api_lib = QPushButton("🔑 Bc 1: Cấu hình API Keys")
        btn_api_lib.setStyleSheet("""
            QPushButton {
                background-color: #ffc107;
                color: #212529;
                font-weight: bold;
                padding: 5px 14px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #e0a800; }
        """)
        btn_api_lib.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        links_layout.addWidget(btn_api_lib)

        btn_ai_studio = QPushButton("🌐 Bc 2: Lấy Key Google AI Studio")
        btn_ai_studio.setStyleSheet("""
            QPushButton {
                background-color: #17a2b8;
                color: white;
                font-weight: bold;
                padding: 5px 14px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #138496; }
        """)
        btn_ai_studio.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://aistudio.google.com/app/apikey")))
        links_layout.addWidget(btn_ai_studio)

        btn_guide = QPushButton("📖 Hướng dẫn sử dụng")
        btn_guide.setStyleSheet("""
            QPushButton {
                background-color: #28a745;
                color: white;
                font-weight: bold;
                padding: 5px 14px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #218838; }
        """)
        btn_guide.clicked.connect(self._open_guide_dialog)
        links_layout.addWidget(btn_guide)

        links_layout.addStretch()

        self.btn_show_log = QPushButton("📜 Nhật ký tiến trình (Log)")
        self.btn_show_log.setStyleSheet("""
            QPushButton {
                background-color: #343a40;
                color: #38bdf8;
                font-weight: bold;
                padding: 5px 16px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #23272b; }
        """)
        self.btn_show_log.clicked.connect(self.log_viewer.show)
        links_layout.addWidget(self.btn_show_log)

        main_layout.addLayout(links_layout)

        # Main Tabs
        self.tabs = QTabWidget()
        self.tab_convert = QWidget()
        self.tab_splitter = QWidget()
        self.tab_config = QWidget()

        self.tabs.addTab(self.tab_convert, "📄 Ảnh, PDF -> WORD")
        self.tabs.addTab(self.tab_splitter, "✂ Chia nhỏ PDF (Sách 400 trang)")
        self.tabs.addTab(self.tab_config, "⚙ Quản lý API Keys")

        self._setup_convert_tab()
        self._setup_splitter_tab()
        self._setup_config_tab()

        main_layout.addWidget(self.tabs)

    def _setup_convert_tab(self):
        layout = QVBoxLayout(self.tab_convert)
        layout.setSpacing(8)

        # File Selection & Drag-and-drop Card
        top_group = QGroupBox("1. Chọn tài liệu PDF scan hoặc File Ảnh")
        top_layout = QVBoxLayout(top_group)

        # Drag and Drop Banner Box
        self.drop_banner = QFrame()
        self.drop_banner.setFrameShape(QFrame.Shape.StyledPanel)
        self.drop_banner.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border: 2px dashed #0078d4;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        banner_layout = QHBoxLayout(self.drop_banner)
        self.lbl_drop_text = QLabel("📥 KÉO & THẢ FILE PDF HOẶC ẢNH VÀO ĐÂY (hoặc bấm nút Chọn File)")
        self.lbl_drop_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_drop_text.setStyleSheet("font-size: 13px; font-weight: bold; color: #005a9e;")
        banner_layout.addWidget(self.lbl_drop_text)

        btn_browse_banner = QPushButton("📂 Chọn File...")
        btn_browse_banner.setStyleSheet("""
            QPushButton {
                background-color: #0078d4;
                color: white;
                font-weight: bold;
                padding: 6px 18px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #005a9e; }
        """)
        btn_browse_banner.clicked.connect(self._browse_file)
        banner_layout.addWidget(btn_browse_banner)
        top_layout.addWidget(self.drop_banner)

        # Path line edit
        file_h = QHBoxLayout()
        self.txt_file_path = QLineEdit()
        self.txt_file_path.setPlaceholderText("Đường dẫn file PDF hoặc Ảnh sẽ hiển thị tại đây...")
        file_h.addWidget(self.txt_file_path)

        btn_browse = QPushButton("Duyệt...")
        btn_browse.clicked.connect(self._browse_file)
        file_h.addWidget(btn_browse)
        top_layout.addLayout(file_h)

        # Page range selection
        range_h = QHBoxLayout()
        self.radio_all_pages = QRadioButton("Toàn bộ file (Chưa chọn file)")
        self.radio_all_pages.setChecked(True)
        self.radio_custom_pages = QRadioButton("Chọn dải trang:")

        self.bg_pages = QButtonGroup()
        self.bg_pages.addButton(self.radio_all_pages)
        self.bg_pages.addButton(self.radio_custom_pages)

        self.txt_page_range = QLineEdit()
        self.txt_page_range.setPlaceholderText("Ví dụ: 1-4 hoặc 1-15, 20, 25-40")
        self.txt_page_range.setEnabled(False)
        self.radio_custom_pages.toggled.connect(lambda v: self.txt_page_range.setEnabled(v))

        range_h.addWidget(self.radio_all_pages)
        range_h.addWidget(self.radio_custom_pages)
        range_h.addWidget(self.txt_page_range)
        range_h.addStretch()
        top_layout.addLayout(range_h)

        layout.addWidget(top_group)

        # Options check boxes (matching ToolMathpix)
        opts_group = QGroupBox("2. Tùy chọn xử lý MathType & Hình ảnh")
        opts_layout = QHBoxLayout(opts_group)

        opts = self.config.get("options", {})
        col1 = QVBoxLayout()
        self.chk_create_word = QCheckBox("Tạo file Word (.docx) khi hoàn tất")
        self.chk_create_word.setChecked(opts.get("create_word", True))
        self.chk_normalize_gemini = QCheckBox("Chuẩn hóa công thức Toán & MathType")
        self.chk_normalize_gemini.setChecked(opts.get("normalize_gemini", True))
        self.chk_toggle_tex = QCheckBox("Tự động mở Toggle TeX khi mở Word")
        self.chk_toggle_tex.setChecked(opts.get("toggle_tex", False))
        self.chk_enhance_scans = QCheckBox("Tẩy trắng nền, khử bóng đen & xoay thẳng trang 300 DPI (OpenCV)")
        self.chk_enhance_scans.setChecked(opts.get("enhance_scans", True))
        self.chk_remove_stamps = QCheckBox("🧹 Tự động xóa Watermark PDF, dấu mộc đỏ & tách nền bàn ảnh chụp")
        self.chk_remove_stamps.setChecked(opts.get("remove_stamps", True))
        self.chk_auto_columns = QCheckBox("Tự động bóc tách trang in 2 cột (Sách scan / Đề thi 2 cột)")
        self.chk_auto_columns.setChecked(opts.get("auto_detect_columns", True))
        self.chk_export_tex = QCheckBox("Xuất song song file LaTeX (.tex) cho TeXmaker / Overleaf")
        self.chk_export_tex.setChecked(opts.get("export_tex", False))
        col1.addWidget(self.chk_create_word)
        col1.addWidget(self.chk_normalize_gemini)
        col1.addWidget(self.chk_toggle_tex)
        col1.addWidget(self.chk_enhance_scans)
        col1.addWidget(self.chk_remove_stamps)
        col1.addWidget(self.chk_auto_columns)
        col1.addWidget(self.chk_export_tex)

        col2 = QVBoxLayout()
        self.chk_vietnamese_math = QCheckBox("Chữ Việt trong công thức (\\text{...})")
        self.chk_vietnamese_math.setChecked(opts.get("vietnamese_in_math", True))
        saver_opt = opts.get("compact_paper_saver", True)
        self.chk_compact_paper_saver = QCheckBox("🌿 Fit trang tối ưu tiết kiệm giấy (Lề 0.7cm, 11pt, dòng liên tục như file mẫu)")
        self.chk_compact_paper_saver.setChecked(saver_opt)
        self.chk_compact_paper_saver.setToolTip(
            "Tối ưu hóa bố cục để tiết kiệm giấy in tối đa: Lề siêu hẹp (0.7cm), cỡ chữ 11pt, "
            "không chèn ngắt trang trắng giữa các trang scan, gom ý a,b lên cùng hàng để vừa vặn trong ít trang nhất giống file Word mẫu."
        )
        self.chk_decorate_word = QCheckBox("Trang trí Word chuẩn Bộ GD (Times New Roman 13pt, Lề 2cm)")
        self.chk_decorate_word.setChecked(opts.get("decorate_word", False) and (not saver_opt))

        self.chk_compact_paper_saver.toggled.connect(
            lambda v: self.chk_decorate_word.setChecked(False) if v else None
        )
        self.chk_decorate_word.toggled.connect(
            lambda v: self.chk_compact_paper_saver.setChecked(False) if v else None
        )

        self.chk_detect_images = QCheckBox("Tự động nhận diện và cắt hình minh họa vào Word")
        self.chk_detect_images.setChecked(opts.get("detect_and_insert_images", True))
        self.chk_ai_redraw = QCheckBox("✨ AI vẽ lại hình mờ/nghiêng (Giữ nguyên nếu hình gốc đã nét đẹp)")
        self.chk_ai_redraw.setChecked(opts.get("ai_geometry_redraw", True))
        self.chk_smart_layout = QCheckBox("Bố cục thông minh: Đặt hình bên phải câu hỏi (Smart Fluid Layout)")
        self.chk_smart_layout.setChecked(opts.get("smart_layout", True))
        self.chk_format_mc = QCheckBox("Dàn trang trắc nghiệm 4 cột / 2 cột tự động (Chuẩn BGD)")
        self.chk_format_mc.setChecked(opts.get("format_multiple_choice", True))
        self.chk_mcmix = QCheckBox("Trộn đề McMix, SmartTest (Tag [NB], gạch chân đáp án)")
        self.chk_mcmix.setChecked(opts.get("mcmix_compat", False))

        col2.addWidget(self.chk_vietnamese_math)
        col2.addWidget(self.chk_compact_paper_saver)
        col2.addWidget(self.chk_decorate_word)
        col2.addWidget(self.chk_detect_images)
        col2.addWidget(self.chk_ai_redraw)
        col2.addWidget(self.chk_smart_layout)
        col2.addWidget(self.chk_format_mc)
        col2.addWidget(self.chk_mcmix)

        opts_layout.addLayout(col1)
        opts_layout.addLayout(col2)
        layout.addWidget(opts_group)

        # Big Send Action Button
        self.btn_send = QPushButton("🚀 GỬI YÊU CẦU XỬ LÝ (CHUYỂN SANG WORD)")
        self.btn_send.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #d92525, stop:1 #e02424);
                color: white;
                font-size: 15px;
                font-weight: bold;
                padding: 12px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background: #b91c1c;
            }
            QPushButton:disabled {
                background: #9ca3af;
                color: #e5e7eb;
            }
        """)
        self.btn_send.clicked.connect(self._start_conversion)
        layout.addWidget(self.btn_send)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                height: 24px;
                text-align: center;
                font-weight: bold;
                border: 1px solid #d0d7de;
                border-radius: 4px;
                background-color: #f6f8fa;
            }
            QProgressBar::chunk {
                background-color: #28a745;
                border-radius: 3px;
            }
        """)
        layout.addWidget(self.progress_bar)

        # 3. Side-by-Side Visual Diff Splitter (Khung đối chiếu song song: Scan gốc vs Văn bản bóc tách)
        self.preview_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.preview_splitter.setStyleSheet("""
            QSplitter::handle {
                background-color: #cbd5e1;
                width: 5px;
                border-radius: 2px;
            }
            QSplitter::handle:hover {
                background-color: #0078d4;
            }
        """)

        # LEFT PANEL: Original Scanned Page Preview
        left_panel = QWidget()
        left_vbox = QVBoxLayout(left_panel)
        left_vbox.setContentsMargins(0, 0, 0, 0)
        left_vbox.setSpacing(4)

        # Left header bar: Page navigator
        left_bar = QHBoxLayout()
        left_bar.setContentsMargins(4, 2, 4, 2)
        lbl_left_title = QLabel("📄 <b>Trang scan gốc:</b>")
        lbl_left_title.setStyleSheet("color: #0f172a; font-size: 12px;")
        left_bar.addWidget(lbl_left_title)

        self.btn_prev_page = QPushButton("◀")
        self.btn_prev_page.setFixedWidth(28)
        self.btn_prev_page.setToolTip("Trang trước")
        self.btn_prev_page.clicked.connect(self._prev_preview_page)
        self.btn_prev_page.setEnabled(False)
        left_bar.addWidget(self.btn_prev_page)

        self.lbl_page_counter = QLabel("0 / 0")
        self.lbl_page_counter.setStyleSheet("font-weight: bold; color: #1e40af; font-size: 12px;")
        left_bar.addWidget(self.lbl_page_counter)

        self.btn_next_page = QPushButton("▶")
        self.btn_next_page.setFixedWidth(28)
        self.btn_next_page.setToolTip("Trang tiếp")
        self.btn_next_page.clicked.connect(self._next_preview_page)
        self.btn_next_page.setEnabled(False)
        left_bar.addWidget(self.btn_next_page)

        left_bar.addStretch()

        self.btn_fit_page = QPushButton("🔍 Vừa khung")
        self.btn_fit_page.setStyleSheet("font-size: 11px; padding: 2px 8px;")
        self.btn_fit_page.clicked.connect(self._fit_preview_image)
        left_bar.addWidget(self.btn_fit_page)

        left_vbox.addLayout(left_bar)

        # Scroll area for page image
        self.scroll_page_preview = QScrollArea()
        self.scroll_page_preview.setWidgetResizable(True)
        self.scroll_page_preview.setStyleSheet("background-color: #f8fafc; border: 1px solid #d0d7de; border-radius: 4px;")
        self.lbl_page_image = QLabel("Chưa có trang scan nào để xem trước.\nNhấn 'GỬI YÊU CẦU XỬ LÝ' để bắt đầu số hóa.")
        self.lbl_page_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_page_image.setStyleSheet("color: #64748b; font-size: 13px; font-style: italic;")
        self.scroll_page_preview.setWidget(self.lbl_page_image)
        left_vbox.addWidget(self.scroll_page_preview)

        # RIGHT PANEL: Recognized Markdown & LaTeX
        right_panel = QWidget()
        right_vbox = QVBoxLayout(right_panel)
        right_vbox.setContentsMargins(0, 0, 0, 0)
        right_vbox.setSpacing(4)

        right_bar = QHBoxLayout()
        right_bar.setContentsMargins(4, 2, 4, 2)
        lbl_right_title = QLabel("📝 <b>Văn bản & Công thức bóc tách:</b>")
        lbl_right_title.setStyleSheet("color: #0f172a; font-size: 12px;")
        right_bar.addWidget(lbl_right_title)

        right_bar.addStretch()

        self.btn_reocr_page = QPushButton("🔄 Quét lại trang này")
        self.btn_reocr_page.setEnabled(False)
        self.btn_reocr_page.setToolTip("Xóa bộ đệm của riêng trang đang xem và yêu cầu AI quét lại trang này")
        self.btn_reocr_page.setStyleSheet(
            "QPushButton { background-color: #f59e0b; color: white; font-size: 11px; font-weight: bold; padding: 3px 8px; border-radius: 3px; }"
            "QPushButton:hover { background-color: #d97706; }"
            "QPushButton:disabled { background-color: #e2e8f0; color: #94a3b8; }"
        )
        self.btn_reocr_page.clicked.connect(self._reocr_current_page)
        right_bar.addWidget(self.btn_reocr_page)

        self.btn_save_edit_rebuild = QPushButton("💾 Lưu sửa chữ & Xuất lại Word")
        self.btn_save_edit_rebuild.setEnabled(False)
        self.btn_save_edit_rebuild.setToolTip("Lưu nội dung bạn vừa gõ chỉnh sửa ở khung dưới và tạo lại file Word (.docx) ngay lập tức không tốn API")
        self.btn_save_edit_rebuild.setStyleSheet(
            "QPushButton { background-color: #0284c7; color: white; font-size: 11px; font-weight: bold; padding: 3px 8px; border-radius: 3px; }"
            "QPushButton:hover { background-color: #0369a1; }"
            "QPushButton:disabled { background-color: #e2e8f0; color: #94a3b8; }"
        )
        self.btn_save_edit_rebuild.clicked.connect(self._save_edited_text_and_rebuild)
        right_bar.addWidget(self.btn_save_edit_rebuild)

        self.btn_view_mode_page = QPushButton("Trang đang chọn")
        self.btn_view_mode_page.setCheckable(True)
        self.btn_view_mode_page.setChecked(True)
        self.btn_view_mode_page.setStyleSheet("font-size: 11px; padding: 2px 8px;")

        self.btn_view_mode_all = QPushButton("Toàn bộ tài liệu")
        self.btn_view_mode_all.setCheckable(True)
        self.btn_view_mode_all.setStyleSheet("font-size: 11px; padding: 2px 8px;")

        self.bg_view_mode = QButtonGroup()
        self.bg_view_mode.addButton(self.btn_view_mode_page)
        self.bg_view_mode.addButton(self.btn_view_mode_all)
        self.btn_view_mode_page.toggled.connect(self._on_view_mode_changed)

        right_bar.addWidget(self.btn_view_mode_page)
        right_bar.addWidget(self.btn_view_mode_all)

        right_vbox.addLayout(right_bar)

        self.txt_result = QTextEdit()
        self.txt_result.setPlaceholderText("Kết quả văn bản bóc tách và công thức LaTeX sẽ hiển thị trực tiếp tại đây...")
        self.txt_result.setStyleSheet("font-family: 'Consolas', 'Times New Roman'; font-size: 13px; border: 1px solid #d0d7de; border-radius: 4px;")
        right_vbox.addWidget(self.txt_result)

        self.preview_splitter.addWidget(left_panel)
        self.preview_splitter.addWidget(right_panel)
        self.preview_splitter.setSizes([450, 550])

        layout.addWidget(self.preview_splitter)

        # Bottom Action Bar
        bottom_h = QHBoxLayout()
        bottom_h.setSpacing(10)

        self.btn_open_word = QPushButton("📄 Mở file Word")
        self.btn_open_word.setEnabled(False)
        self.btn_open_word.setStyleSheet("""
            QPushButton {
                background-color: #0078d4;
                color: white;
                font-size: 13px;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #005a9e; }
            QPushButton:disabled { background-color: #d1d5db; color: #9ca3af; }
        """)
        self.btn_open_word.clicked.connect(self._open_word_file)
        bottom_h.addWidget(self.btn_open_word)

        self.btn_open_tex = QPushButton("📑 Mở file LaTeX (.tex)")
        self.btn_open_tex.setEnabled(False)
        self.btn_open_tex.setStyleSheet("""
            QPushButton {
                background-color: #7c3aed;
                color: white;
                font-size: 13px;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #6d28d9; }
            QPushButton:disabled { background-color: #d1d5db; color: #9ca3af; }
        """)
        self.btn_open_tex.clicked.connect(self._open_tex_file)
        bottom_h.addWidget(self.btn_open_tex)

        self.btn_open_output = QPushButton("📂 Mở thư mục kết quả")
        self.btn_open_output.setStyleSheet("""
            QPushButton {
                background-color: #17a2b8;
                color: white;
                font-size: 13px;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #138496; }
        """)
        self.btn_open_output.clicked.connect(self._open_output_folder)
        bottom_h.addWidget(self.btn_open_output)

        self.btn_review_images = QPushButton("🖼 Xem lại & chỉnh hình ảnh")
        self.btn_review_images.setEnabled(False)
        self.btn_review_images.setStyleSheet("""
            QPushButton {
                background-color: #28a745;
                color: white;
                font-size: 13px;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #218838; }
            QPushButton:disabled { background-color: #d1d5db; color: #9ca3af; }
        """)
        self.btn_review_images.clicked.connect(self._show_review_dialog)
        bottom_h.addWidget(self.btn_review_images)

        self.btn_copy = QPushButton("📋 Copy nội dung")
        self.btn_copy.setStyleSheet("padding: 8px 14px; font-weight: bold;")
        self.btn_copy.clicked.connect(lambda: self.txt_result.selectAll() or self.txt_result.copy())
        bottom_h.addWidget(self.btn_copy)

        self.btn_copy_tex = QPushButton("📋 Sao chép mã TeX (MathType Alt+\\)")
        self.btn_copy_tex.setToolTip("Sao chép toàn bộ văn bản và công thức LaTeX để dán vào Word, sau đó bấm Alt + \\ để chuyển thành MathType tức thì.")
        self.btn_copy_tex.setStyleSheet("""
            QPushButton {
                background-color: #4b5563;
                color: white;
                font-size: 13px;
                font-weight: bold;
                padding: 8px 14px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #374151; }
        """)
        self.btn_copy_tex.clicked.connect(self._copy_tex_code)
        bottom_h.addWidget(self.btn_copy_tex)

        bottom_h.addStretch()

        layout.addLayout(bottom_h)

    def _setup_splitter_tab(self):
        layout = QVBoxLayout(self.tab_splitter)

        intro = QLabel(
            "<b style='color: #0369a1; font-size: 14px;'>CÔNG CỤ TỰ ĐỘNG CHIA NHỎ PDF SÁCH 400 TRANG:</b><br>"
            "<span style='color: #0f172a; font-size: 13px;'>Cắt nhỏ file PDF scan thành các phần 20 - 50 trang giúp chống đơ Word, không tràn RAM và dễ dàng rà soát từng chương.</span>"
        )
        intro.setStyleSheet("""
            QLabel {
                background-color: #e0f2fe;
                color: #0f172a;
                border: 1px solid #7dd3fc;
                padding: 12px;
                border-radius: 6px;
            }
        """)
        layout.addWidget(intro)

        split_group = QGroupBox("Chọn PDF và cài đặt chia")
        split_layout = QVBoxLayout(split_group)

        f_h = QHBoxLayout()
        self.txt_split_file = QLineEdit()
        self.txt_split_file.setPlaceholderText("Chọn file PDF cần chia...")
        f_h.addWidget(self.txt_split_file)

        btn_browse_split = QPushButton("📂 Chọn PDF...")
        btn_browse_split.setStyleSheet("""
            QPushButton {
                background-color: #0078d4;
                color: #ffffff;
                font-weight: bold;
                padding: 6px 18px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #005a9e; }
        """)
        btn_browse_split.clicked.connect(self._browse_split_pdf)
        f_h.addWidget(btn_browse_split)
        split_layout.addLayout(f_h)

        info_h = QHBoxLayout()
        self.lbl_pdf_info = QLabel("Tổng số trang: Chưa chọn file")
        self.lbl_pdf_info.setStyleSheet("font-weight: bold; color: #0284c7; font-size: 13px;")
        info_h.addWidget(self.lbl_pdf_info)

        info_h.addStretch()

        lbl_chunk = QLabel("Số trang mỗi phần:")
        lbl_chunk.setStyleSheet("font-weight: bold;")
        info_h.addWidget(lbl_chunk)
        self.spin_chunk_size = QSpinBox()
        self.spin_chunk_size.setRange(5, 200)
        self.spin_chunk_size.setValue(30)
        info_h.addWidget(self.spin_chunk_size)
        split_layout.addLayout(info_h)

        btn_do_split = QPushButton("✂ TIẾN HÀNH CHIA NHỎ PDF NGAY")
        btn_do_split.setStyleSheet("""
            QPushButton {
                background-color: #28a745;
                color: white;
                font-size: 14px;
                font-weight: bold;
                padding: 10px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #218838;
            }
        """)
        btn_do_split.clicked.connect(self._do_split_pdf)
        split_layout.addWidget(btn_do_split)

        layout.addWidget(split_group)

        self.list_split_results = QListWidget()
        layout.addWidget(QLabel("Danh sách các file PDF đã chia:"))
        layout.addWidget(self.list_split_results)

        btn_open_folder = QPushButton("📂 Mở thư mục chứa file đã chia")
        btn_open_folder.clicked.connect(lambda: self._open_folder_safe(app_path("output", "split_pdf")))
        layout.addWidget(btn_open_folder)

    def _open_folder_safe(self, folder_path: str):
        os.makedirs(folder_path, exist_ok=True)
        os.startfile(folder_path)

    def _setup_config_tab(self):
        layout = QVBoxLayout(self.tab_config)

        # Gemini API Keys
        key_group = QGroupBox("Danh sách Google Gemini API Keys (Xoay tua đa luồng tự động)")
        key_layout = QVBoxLayout(key_group)

        self.list_keys = QListWidget()
        for k in self.config.get("api_keys", []):
            self.list_keys.addItem(k)
        key_layout.addWidget(self.list_keys)

        add_h = QHBoxLayout()
        self.txt_new_key = QLineEdit()
        self.txt_new_key.setPlaceholderText("Nhập hoặc dán 1 hay nhiều API Keys (cách nhau bằng dấu phẩy / xuống dòng)...")
        self.txt_new_key.returnPressed.connect(self._add_key)
        add_h.addWidget(self.txt_new_key)

        btn_add_key = QPushButton("➕ Thêm Key")
        btn_add_key.clicked.connect(self._add_key)
        add_h.addWidget(btn_add_key)

        btn_paste_keys = QPushButton("📋 Dán nhiều Keys")
        btn_paste_keys.setToolTip("Dán nhanh toàn bộ danh sách API Key đang copy trong Clipboard (mỗi dòng 1 key)")
        btn_paste_keys.clicked.connect(self._paste_keys_from_clipboard)
        add_h.addWidget(btn_paste_keys)

        btn_del_key = QPushButton("🗑 Xóa Key")
        btn_del_key.clicked.connect(self._del_key)
        add_h.addWidget(btn_del_key)
        key_layout.addLayout(add_h)

        tools_h = QHBoxLayout()
        self.btn_test_keys = QPushButton("🩺 Kiểm tra tất cả Keys")
        self.btn_test_keys.setStyleSheet("QPushButton { background-color: #0284c7; color: white; font-weight: bold; padding: 5px 12px; border-radius: 4px; } QPushButton:hover { background-color: #0369a1; }")
        self.btn_test_keys.clicked.connect(self._test_all_keys)
        tools_h.addWidget(self.btn_test_keys)

        btn_export_keys = QPushButton("📤 Xuất Keys ra file (.json)")
        btn_export_keys.setToolTip("Lưu danh sách API Keys ra file riêng để copy sang máy tính khác bằng USB/Zalo (không lo lộ trên GitHub)")
        btn_export_keys.clicked.connect(self._export_keys_file)
        tools_h.addWidget(btn_export_keys)

        btn_import_keys = QPushButton("📥 Nhập Keys từ file (.json)")
        btn_import_keys.setToolTip("Nạp nhanh file cấu hình API Keys từ máy cũ vào máy mới chỉ với 1 cú nhấp chuột")
        btn_import_keys.clicked.connect(self._import_keys_file)
        tools_h.addWidget(btn_import_keys)

        tools_h.addStretch()
        key_layout.addLayout(tools_h)

        layout.addWidget(key_group)

        # Model & threshold & Multi-Workers
        model_group = QGroupBox("Cấu hình Tăng tốc Xử lý & Model AI (Độc lập Đọc Chữ / Vẽ Hình)")
        m_layout = QGridLayout(model_group)
        m_layout.setContentsMargins(15, 15, 15, 15)
        m_layout.setHorizontalSpacing(15)
        m_layout.setVerticalSpacing(10)

        recommended_ocr_models = [
            "gemini-3-flash-preview",
            "gemini-3.5-flash-lite",
            "gemini-4-hydrogen",
            "gemini-flash-lite-latest",
        ]
        recommended_fig_models = [
            "gemini-4-hydrogen",
            "gemini-3-flash-preview",
            "gemini-3.5-flash-lite",
            "gemini-4-neon",
            "gemini-3.1-pro-preview",
        ]

        m_layout.addWidget(QLabel("Model Đọc Chữ & Công Thức (OCR):"), 0, 0)
        self.cb_model = QComboBox()
        self.cb_model.setEditable(True)
        self.cb_model.addItems(recommended_ocr_models)
        self.cb_model.setCurrentText(self.config.get("model", "gemini-3-flash-preview"))
        self.cb_model.setToolTip("gemini-3-flash-preview: Thông minh & ổn định (~20s/trang). Đổi sang gemini-3.5-flash-lite nếu cần quét siêu tốc (~9s/trang).")
        m_layout.addWidget(self.cb_model, 0, 1)

        m_layout.addWidget(QLabel("Số luồng chạy song song (Multi-Workers):"), 0, 2)
        self.spin_workers = QSpinBox()
        self.spin_workers.setRange(1, 10)
        self.spin_workers.setValue(int(self.config.get("concurrent_workers", len(self.config.get("api_keys", [])) or 4)))
        self.spin_workers.setToolTip("Khuyên dùng: 4-6 luồng với 7 Keys để chạy đa luồng mượt mà.")
        m_layout.addWidget(self.spin_workers, 0, 3)

        m_layout.addWidget(QLabel("Model Vẽ Lại Hình Học (AI Artist):"), 1, 0)
        self.cb_figure_model = QComboBox()
        self.cb_figure_model.setEditable(True)
        self.cb_figure_model.addItems(recommended_fig_models)
        self.cb_figure_model.setCurrentText(self.config.get("figure_model") or "gemini-4-hydrogen")
        self.cb_figure_model.setToolTip("gemini-4-hydrogen (mặc định): Suy luận sâu vẽ hình 2D/3D chuẩn (timeout 90s), tự dự phòng sang gemini-3-flash-preview nếu bận.")
        m_layout.addWidget(self.cb_figure_model, 1, 1)

        m_layout.addWidget(QLabel("Ngưỡng trễ đổi Key (giây):"), 1, 2)
        self.spin_threshold = QSpinBox()
        self.spin_threshold.setRange(10, 120)
        self.spin_threshold.setValue(int(self.config.get("slow_threshold_seconds", 35)))
        m_layout.addWidget(self.spin_threshold, 1, 3)

        lbl_hint = QLabel(
            "✨ <i>Cấu hình tối ưu: OCR dùng <b>gemini-3-flash-preview</b> (ổn định ~20s/trang, không 503), "
            "còn Vẽ lại hình học dùng <b>gemini-4-hydrogen</b> (suy luận sâu, tự dự phòng 3-flash-preview nếu bận).</i>"
        )
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet("color: #0078d4; font-size: 11px;")
        m_layout.addWidget(lbl_hint, 2, 0, 1, 4)

        layout.addWidget(model_group)

        btn_save_cfg = QPushButton("💾 LƯU CẤU HÌNH VÀO FILE")
        btn_save_cfg.setStyleSheet("background-color: #0078d4; color: white; font-weight: bold; padding: 10px;")
        btn_save_cfg.clicked.connect(self._save_config_from_ui)
        layout.addWidget(btn_save_cfg)

        layout.addStretch()

    # Drag and Drop handlers
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            for u in urls:
                fpath = u.toLocalFile()
                if fpath.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg', '.webp')):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent):
        if event.mimeData().hasUrls():
            files = []
            for u in event.mimeData().urls():
                fpath = u.toLocalFile()
                if fpath.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg', '.webp')):
                    files.append(fpath)
            if files:
                self._set_selected_files(files)
                event.acceptProposedAction()
                return
        event.ignore()

    def _set_selected_file(self, fpath: str):
        self._set_selected_files([fpath])

    def _set_selected_files(self, file_paths: List[str]):
        if not file_paths:
            return
        self.batch_queue = list(file_paths)
        self.batch_index = 0
        self.batch_completed = []

        if len(file_paths) == 1:
            fpath = file_paths[0]
            self.txt_file_path.setText(fpath)
            base_name = os.path.basename(fpath)
            if fpath.lower().endswith(".pdf"):
                try:
                    count = PDFProcessor.get_page_count(fpath)
                    self.radio_all_pages.setText(f"Toàn bộ file ({count} trang)")
                    self.lbl_drop_text.setText(f"✔ ĐÃ CHỌN: {base_name} ({count} trang) — Sẵn sàng chuyển đổi!")
                except Exception:
                    self.lbl_drop_text.setText(f"✔ ĐÃ CHỌN: {base_name}")
                self.radio_custom_pages.setEnabled(True)
            else:
                self.radio_all_pages.setText("Toàn bộ file (1 ảnh)")
                self.lbl_drop_text.setText(f"✔ ĐÃ CHỌN: {base_name} (1 ảnh)")
                self.radio_custom_pages.setEnabled(False)
                self.radio_all_pages.setChecked(True)
        else:
            first_name = os.path.basename(file_paths[0])
            self.txt_file_path.setText(f"[Hàng đợi {len(file_paths)} files] {first_name}, ...")
            self.lbl_drop_text.setText(
                f"✔ ĐÃ CHỌN HÀNG ĐỢI {len(file_paths)} FILE (Sẽ tự động chuyển đổi lần lượt toàn bộ sang Word)!"
            )
            self.radio_all_pages.setChecked(True)
            self.radio_all_pages.setText(f"Tất cả các trang ({len(file_paths)} files)")
            self.radio_custom_pages.setEnabled(False)
            self.txt_page_range.setEnabled(False)

        self.tabs.setCurrentIndex(0)

    def _browse_file(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Chọn một hoặc nhiều tài liệu (PDF, Ảnh)",
            "",
            "PDF & Ảnh (*.pdf *.png *.jpg *.jpeg *.webp)"
        )
        if files:
            self._set_selected_files(files)

    def _open_guide_dialog(self):
        msg = (
            "<h3>HƯỚNG DẪN SỬ DỤNG NHANH</h3>"
            "<ol>"
            "<li><b>Chọn file:</b> Kéo thả file PDF hoặc Ảnh vào khung, hoặc bấm nút 'Chọn File'.</li>"
            "<li><b>Chọn trang:</b> Chọn 'Toàn bộ file' hoặc gõ dải trang muốn làm (ví dụ 1-4).</li>"
            "<li><b>Bắt đầu:</b> Bấm nút màu đỏ <b>'GỬI YÊU CẦU XỬ LÝ'</b>. Hệ thống tự động xoay tua 3 API key và chuyển đổi sang Word.</li>"
            "<li><b>Xem lại hình:</b> Nếu bài có hình học/minh họa, bạn có thể bấm <b>'Xem lại & chỉnh hình ảnh'</b> để bật/tắt hình hoặc sửa khung cắt.</li>"
            "<li><b>Mở Word:</b> Bấm <b>'Mở file Word'</b> để xem kết quả. Các công thức toán đã là OMML chuẩn MathType.</li>"
            "</ol>"
            "<p><i>Lưu ý: Với sách scan dài ~400 trang, bạn có thể dùng tab <b>'Chia nhỏ PDF'</b> để chia thành từng phần 30 trang giúp máy xử lý nhanh và an toàn nhất!</i></p>"
        )
        QMessageBox.information(self, "Hướng dẫn sử dụng", msg)

    def _browse_split_pdf(self):
        f, _ = QFileDialog.getOpenFileName(self, "Chọn file PDF lớn", "", "PDF Files (*.pdf)")
        if f:
            self.txt_split_file.setText(f)
            count = PDFProcessor.get_page_count(f)
            self.lbl_pdf_info.setText(f"Tổng số trang: {count} trang")

    def _do_split_pdf(self):
        pdf_path = self.txt_split_file.text().strip()
        if not pdf_path or not os.path.exists(pdf_path):
            QMessageBox.warning(self, "Lỗi", "Vui lòng chọn file PDF hợp lệ!")
            return

        chunk = self.spin_chunk_size.value()
        out_dir = app_path("output", "split_pdf")
        created = PDFProcessor.split_pdf(pdf_path, out_dir, chunk)

        self.list_split_results.clear()
        for c in created:
            self.list_split_results.addItem(os.path.basename(c))

        QMessageBox.information(self, "Thành công", f"Đã chia thành {len(created)} file PDF nhỏ trong thư mục output/split_pdf!")

    def _parse_and_append_keys(self, raw_text: str) -> int:
        existing = {self.list_keys.item(i).text().strip() for i in range(self.list_keys.count())}
        normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").replace(",", "\n").replace(";", "\n")
        added = 0
        for line in normalized.split("\n"):
            for token in line.strip().split():
                cand = token.strip().strip("'\"")
                if is_valid_api_key_format(cand) and cand not in existing:
                    self.list_keys.addItem(cand)
                    existing.add(cand)
                    added += 1
        return added

    def _add_key(self):
        raw = self.txt_new_key.text().strip()
        if not raw:
            return
        added = self._parse_and_append_keys(raw)
        if added > 0:
            self.txt_new_key.clear()
        else:
            QMessageBox.warning(self, "Key không hợp lệ", "API Key vừa nhập không đúng định dạng hoặc đã có sẵn trong danh sách!")

    def _paste_keys_from_clipboard(self):
        clip_text = QApplication.clipboard().text() or ""
        if not clip_text.strip():
            QMessageBox.information(self, "Clipboard trống", "Chưa có nội dung văn bản nào trong Clipboard để dán.")
            return
        added = self._parse_and_append_keys(clip_text)
        if added > 0:
            QMessageBox.information(self, "Đã thêm API Keys", f"Đã tự động tách và thêm {added} API Key mới! Hãy bấm 'LƯU CẤU HÌNH VÀO FILE'.")
        else:
            QMessageBox.warning(self, "Không tìm thấy Key mới", "Không tìm thấy API Key hợp lệ nào mới trong Clipboard (hoặc tất cả đã tồn tại).")

    def _del_key(self):
        item = self.list_keys.currentItem()
        if item:
            self.list_keys.takeItem(self.list_keys.row(item))

    def _test_all_keys(self):
        keys = [self.list_keys.item(i).text().strip() for i in range(self.list_keys.count()) if is_valid_api_key_format(self.list_keys.item(i).text())]
        if not keys:
            QMessageBox.warning(self, "Chưa có Key", "Danh sách chưa có API Key nào để kiểm tra!")
            return
        self.btn_test_keys.setEnabled(False)
        self.btn_test_keys.setText("⏳ Đang kiểm tra Keys...")
        model = self.cb_model.currentText()
        self.key_test_worker = KeyTestWorker(keys, model)
        self.key_test_worker.result_signal.connect(self._on_test_keys_finished)
        self.key_test_worker.start()

    def _on_test_keys_finished(self, results: list):
        self.btn_test_keys.setEnabled(True)
        self.btn_test_keys.setText("🩺 Kiểm tra tất cả Keys")
        lines = []
        ok_count = 0
        for idx_num, key, ok, detail in results:
            masked = f"{key[:10]}...{key[-4:]}" if len(key) > 16 else key
            icon = "✅" if ok else "❌"
            if ok:
                ok_count += 1
            lines.append(f"{icon} Key #{idx_num} ({masked}): {detail}")
        summary = f"Kết quả kiểm tra với model '{self.cb_model.currentText()}': {ok_count}/{len(results)} Key hoạt động tốt.\n\n" + "\n".join(lines)
        QMessageBox.information(self, "Kết quả kiểm tra API Keys", summary)

    def _export_keys_file(self):
        keys = [self.list_keys.item(i).text().strip() for i in range(self.list_keys.count()) if is_valid_api_key_format(self.list_keys.item(i).text())]
        if not keys:
            QMessageBox.warning(self, "Chưa có Key", "Chưa có API Key nào để xuất!")
            return
        save_path, _ = QFileDialog.getSaveFileName(self, "Xuất file cấu hình API Keys", "gemini_keys_backup.json", "JSON Files (*.json)")
        if not save_path:
            return
        payload = {
            "api_keys": keys,
            "model": self.cb_model.currentText().strip(),
            "figure_model": self.cb_figure_model.currentText().strip(),
            "concurrent_workers": self.spin_workers.value(),
            "slow_threshold_seconds": self.spin_threshold.value()
        }
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        QMessageBox.information(self, "Xuất thành công", f"Đã lưu {len(keys)} API Keys ra file:\n{save_path}\n\nBạn có thể copy file này sang máy khác và bấm 'Nhập Keys từ file'.")

    def _import_keys_file(self):
        open_path, _ = QFileDialog.getOpenFileName(self, "Chọn file chứa API Keys (.json hoặc .txt)", "", "JSON / Text (*.json *.txt)")
        if not open_path or not os.path.exists(open_path):
            return
        try:
            with open(open_path, "r", encoding="utf-8") as f:
                raw = f.read()
            added = 0
            if open_path.lower().endswith(".json"):
                data = json.loads(raw)
                if isinstance(data, dict):
                    for k in data.get("api_keys", []):
                        added += self._parse_and_append_keys(str(k))
                    if data.get("model"):
                        self.cb_model.setCurrentText(str(data["model"]))
                    if data.get("figure_model"):
                        self.cb_figure_model.setCurrentText(str(data["figure_model"]))
                    if data.get("concurrent_workers"):
                        self.spin_workers.setValue(int(data["concurrent_workers"]))
                elif isinstance(data, list):
                    for k in data:
                        added += self._parse_and_append_keys(str(k))
            else:
                added = self._parse_and_append_keys(raw)

            self._save_config_from_ui()
        except Exception as e:
            QMessageBox.critical(self, "Lỗi đọc file", f"Không thể nạp file cấu hình: {e}")

    def _collect_ui_options(self) -> Dict[str, Any]:
        return {
            "create_word": self.chk_create_word.isChecked(),
            "normalize_gemini": self.chk_normalize_gemini.isChecked(),
            "toggle_tex": self.chk_toggle_tex.isChecked(),
            "compact_paper_saver": self.chk_compact_paper_saver.isChecked(),
            "vietnamese_in_math": self.chk_vietnamese_math.isChecked(),
            "decorate_word": self.chk_decorate_word.isChecked(),
            "detect_and_insert_images": self.chk_detect_images.isChecked(),
            "ai_geometry_redraw": self.chk_ai_redraw.isChecked(),
            "smart_layout": self.chk_smart_layout.isChecked(),
            "format_multiple_choice": self.chk_format_mc.isChecked(),
            "enhance_scans": self.chk_enhance_scans.isChecked(),
            "remove_stamps": self.chk_remove_stamps.isChecked(),
            "auto_detect_columns": self.chk_auto_columns.isChecked(),
            "export_tex": self.chk_export_tex.isChecked(),
            "mcmix_compat": self.chk_mcmix.isChecked()
        }

    def _save_config_from_ui(self):
        keys = [self.list_keys.item(i).text().strip() for i in range(self.list_keys.count()) if is_valid_api_key_format(self.list_keys.item(i).text())]
        self.config["api_keys"] = keys
        self.config["model"] = self.cb_model.currentText().strip() or "gemini-3-flash-preview"
        self.config["figure_model"] = self.cb_figure_model.currentText().strip() or "gemini-4-hydrogen"
        self.config["slow_threshold_seconds"] = self.spin_threshold.value()
        self.config["concurrent_workers"] = self.spin_workers.value()
        self.config["options"] = self._collect_ui_options()
        self._save_config()
        QMessageBox.information(self, "Thành công", f"Đã lưu cấu hình thành công ({len(keys)} API Keys)!")

    def _start_conversion(self):
        # Validate batch files or input path
        if not self.batch_queue:
            manual_path = self.txt_file_path.text().strip()
            if manual_path and os.path.exists(manual_path):
                self.batch_queue = [manual_path]
            else:
                QMessageBox.warning(self, "Lỗi", "Vui lòng chọn file PDF hoặc Ảnh trước!")
                return

        ui_keys = [self.list_keys.item(i).text().strip() for i in range(self.list_keys.count()) if is_valid_api_key_format(self.list_keys.item(i).text())]
        if ui_keys:
            self.config["api_keys"] = ui_keys
        keys = [k for k in self.config.get("api_keys", []) if is_valid_api_key_format(k)]
        if not keys:
            QMessageBox.warning(self, "Thiếu API Key", "Vui lòng thêm ít nhất 1 Gemini API Key hợp lệ trong tab '⚙ Quản lý API Keys'!")
            self.tabs.setCurrentIndex(2)
            return

        # Update options in config
        self.config["model"] = self.cb_model.currentText().strip() or "gemini-3-flash-preview"
        self.config["figure_model"] = self.cb_figure_model.currentText().strip() or "gemini-4-hydrogen"
        self.config["slow_threshold_seconds"] = self.spin_threshold.value()
        self.config["concurrent_workers"] = self.spin_workers.value()
        self.config["options"] = self._collect_ui_options()
        self._save_config()

        self.reocr_single_page_num = None
        self.batch_index = 0
        self.batch_completed = []

        # Show Log Viewer
        self.log_viewer.clear_logs()
        self.log_viewer.show()

        self._process_batch_item(0)

    def _process_batch_item(self, index: int):
        if index >= len(self.batch_queue):
            self._on_batch_all_finished()
            return

        file_path = self.batch_queue[index]
        if not os.path.exists(file_path):
            self.log_viewer.append_log(f"⚠ Bỏ qua file không tồn tại: {file_path}", "warning")
            self.batch_index += 1
            self._process_batch_item(self.batch_index)
            return

        # Determine pages
        if len(self.batch_queue) > 1:
            # Batch mode: always process all pages
            if file_path.lower().endswith(".pdf"):
                try:
                    total_pages = PDFProcessor.get_page_count(file_path)
                    pages = list(range(1, total_pages + 1))
                except Exception as e:
                    self.log_viewer.append_log(f"Lỗi đọc PDF {file_path}: {e}", "error")
                    pages = [1]
            else:
                pages = [1]
        else:
            # Single file mode: check page options
            if file_path.lower().endswith(".pdf"):
                total_pages = PDFProcessor.get_page_count(file_path)
                if self.radio_all_pages.isChecked():
                    pages = list(range(1, total_pages + 1))
                else:
                    pages = PDFProcessor.parse_page_ranges(self.txt_page_range.text(), total_pages)
            else:
                pages = [1]

        self.last_file_path = file_path
        self.last_pages_processed = pages
        self.btn_send.setEnabled(False)
        total_batch = len(self.batch_queue)
        base_name = os.path.basename(file_path)

        if total_batch > 1:
            self.btn_send.setText(f"⏳ ĐANG XỬ LÝ [{index + 1}/{total_batch}]: {base_name}")
            self.log_viewer.append_log(f"\n========================================", "info")
            self.log_viewer.append_log(f"📦 BẮT ĐẦU FILE [{index + 1}/{total_batch}]: {base_name}", "info")
            self.log_viewer.append_log(f"========================================", "info")
        else:
            self.btn_send.setText("⏳ ĐANG XỬ LÝ CHUYỂN SANG WORD...")

        self.btn_open_word.setEnabled(False)
        self.btn_open_tex.setEnabled(False)
        self.btn_review_images.setEnabled(False)
        self.txt_result.clear()
        self.current_figures.clear()

        # Reset visual diff preview
        self.processed_pages_data.clear()
        self.preview_page_list.clear()
        self.current_preview_page_idx = 0
        self._update_preview_display()

        self.worker = OCRWorker(file_path, pages, self.config, self.cache_manager)
        self.worker.log_signal.connect(self.log_viewer.append_log)
        self.worker.progress_signal.connect(self._on_progress)
        self.worker.page_completed_signal.connect(self._on_page_completed)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.error_signal.connect(self._on_error)
        self.worker.start()

    def _stop_processing(self):
        self.batch_queue = []
        if self.worker and self.worker.isRunning():
            self.worker.stop()
        self.btn_send.setEnabled(True)
        self.btn_send.setText("🚀 GỬI YÊU CẦU XỬ LÝ (CHUYỂN SANG WORD)")
        self.progress_bar.setFormat("Đã dừng tiến trình!")

    def _on_progress(self, current: int, total: int, text: str):
        pct = int((current / total) * 100)
        self.progress_bar.setValue(pct)
        if len(self.batch_queue) > 1:
            self.progress_bar.setFormat(f"[{self.batch_index + 1}/{len(self.batch_queue)}] {text} ({pct}%)")
        else:
            self.progress_bar.setFormat(f"{text} ({pct}%)")

    def _prev_preview_page(self):
        if self.preview_page_list and self.current_preview_page_idx > 0:
            self.current_preview_page_idx -= 1
            self._update_preview_display()

    def _next_preview_page(self):
        if self.preview_page_list and self.current_preview_page_idx < len(self.preview_page_list) - 1:
            self.current_preview_page_idx += 1
            self._update_preview_display()

    def _on_view_mode_changed(self):
        self._update_preview_display()

    def _fit_preview_image(self):
        self._update_preview_display()

    def _update_preview_display(self):
        if not hasattr(self, 'lbl_page_counter') or not hasattr(self, 'lbl_page_image'):
            return

        if not self.preview_page_list:
            self.lbl_page_counter.setText("0 / 0")
            self.btn_prev_page.setEnabled(False)
            self.btn_next_page.setEnabled(False)
            if hasattr(self, "btn_reocr_page"):
                self.btn_reocr_page.setEnabled(False)
            if hasattr(self, "btn_save_edit_rebuild"):
                self.btn_save_edit_rebuild.setEnabled(False)
            self.lbl_page_image.setPixmap(QPixmap())
            self.lbl_page_image.setText("Chưa có trang scan nào để xem trước.\nNhấn 'GỬI YÊU CẦU XỬ LÝ' để bắt đầu số hóa.")
            return

        total = len(self.preview_page_list)
        idx = max(0, min(self.current_preview_page_idx, total - 1))
        self.current_preview_page_idx = idx
        p_num = self.preview_page_list[idx]

        self.lbl_page_counter.setText(f"Trang {p_num} ({idx + 1}/{total})")
        self.btn_prev_page.setEnabled(idx > 0)
        self.btn_next_page.setEnabled(idx < total - 1)
        is_busy = bool(self.worker and self.worker.isRunning())
        if hasattr(self, "btn_reocr_page"):
            self.btn_reocr_page.setEnabled(not is_busy)
        if hasattr(self, "btn_save_edit_rebuild"):
            self.btn_save_edit_rebuild.setEnabled((not is_busy) and self.btn_view_mode_page.isChecked())

        # Cập nhật ảnh cột trái (Scan gốc)
        page_data = self.processed_pages_data.get(p_num, {})
        img_path = page_data.get("image_path", "")
        if img_path and os.path.exists(img_path):
            pixmap = QPixmap(img_path)
            if not pixmap.isNull():
                viewport_w = self.scroll_page_preview.viewport().width() - 16
                avail_w = max(240, viewport_w)
                scaled_pixmap = pixmap.scaledToWidth(avail_w, Qt.TransformationMode.SmoothTransformation)
                self.lbl_page_image.setPixmap(scaled_pixmap)
                self.lbl_page_image.setText("")
            else:
                self.lbl_page_image.setPixmap(QPixmap())
                self.lbl_page_image.setText(f"[Lỗi đọc ảnh trang {p_num}]")
        else:
            self.lbl_page_image.setPixmap(QPixmap())
            self.lbl_page_image.setText(f"[Đang chuẩn bị ảnh trang {p_num}...]")

        # Cập nhật văn bản cột phải (Văn bản & Công thức bóc tách)
        if self.btn_view_mode_page.isChecked():
            page_text = page_data.get("markdown", "")
            self.txt_result.setPlainText(page_text)
        else:
            full_parts = []
            for pn in self.preview_page_list:
                md = self.processed_pages_data.get(pn, {}).get("markdown", "")
                full_parts.append(f"--- [Trang {pn}] ---\n" + md)
            self.txt_result.setPlainText("\n\n".join(full_parts))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'lbl_page_image') and hasattr(self, 'scroll_page_preview'):
            if self.preview_page_list and not self.lbl_page_image.pixmap().isNull():
                self._update_preview_display()

    def _on_page_completed(self, p_num: int, text: str, figs: list):
        doc_dir = self.cache_manager.get_document_cache_dir(self.last_file_path) if self.last_file_path else "cache"
        page_img_path = os.path.join(doc_dir, f"page_{p_num:04d}.png")
        self.processed_pages_data[p_num] = {
            "image_path": page_img_path,
            "markdown": text,
            "figures": figs
        }
        if p_num not in self.preview_page_list:
            self.preview_page_list.append(p_num)
            self.preview_page_list.sort()

        self.current_preview_page_idx = self.preview_page_list.index(p_num)
        self._update_preview_display()

    def _on_finished(self, docx_path: str, full_text: str, all_figures: list, all_markdown: list, per_page_image_maps: dict):
        # Xử lý riêng khi người dùng bấm "🔄 Quét lại trang này" cho 1 trang lẻ
        if self.reocr_single_page_num is not None:
            target_p = self.reocr_single_page_num
            self.reocr_single_page_num = None
            self.btn_send.setEnabled(True)
            self.btn_send.setText("🚀 GỬI YÊU CẦU XỬ LÝ (CHUYỂN SANG WORD)")

            new_md = all_markdown[0] if all_markdown else ""
            if target_p in self.last_pages_processed:
                p_idx = self.last_pages_processed.index(target_p)
                if p_idx < len(self.last_markdown_pages):
                    self.last_markdown_pages[p_idx] = new_md

            # Thay thế danh sách hình của riêng trang target_p
            other_figs = [f for f in self.current_figures if f.get("page_num") != target_p]
            merged_figs = other_figs + list(all_figures)
            merged_figs.sort(key=lambda x: (x.get("page_num", 1), x.get("id", "")))
            for idx_f, fig in enumerate(merged_figs, 1):
                fig["display_num"] = idx_f
            self.current_figures = merged_figs

            self.btn_review_images.setEnabled(True)
            self.btn_review_images.setText(f"🖼 Xem lại & chỉnh hình ảnh ({len(self.current_figures)} hình)")
            self._update_preview_display()
            self._rebuild_word_with_figures(silent=True)
            QMessageBox.information(self, "Quét lại hoàn tất", f"Đã quét lại Trang {target_p} và cập nhật xong file Word (.docx)!")
            return

        self.batch_completed.append((self.last_file_path, docx_path))
        self.last_docx_path = docx_path
        self.current_figures = all_figures
        self.last_markdown_pages = all_markdown
        self._update_preview_display()

        if docx_path and os.path.exists(docx_path):
            self.btn_open_word.setEnabled(True)

        base_name = os.path.splitext(os.path.basename(self.last_file_path))[0] if self.last_file_path else ""
        candidate_tex = os.path.join(app_path("output"), f"{base_name}_Converted.tex")
        if os.path.exists(candidate_tex):
            self.last_tex_path = candidate_tex
            self.btn_open_tex.setEnabled(True)

        self.btn_review_images.setEnabled(True)
        self.btn_review_images.setText(f"🖼 Xem lại & chỉnh hình ảnh ({len(self.current_figures)} hình)")

        # Auto Toggle TeX or Open Word if checked
        if docx_path and self.chk_toggle_tex.isChecked():
            WordBuilder.trigger_word_toggle_tex(docx_path)

        # Check if batch has next item
        if self.batch_index + 1 < len(self.batch_queue):
            self.batch_index += 1
            self.log_viewer.append_log(
                f"✅ Đã xong file {self.batch_index}/{len(self.batch_queue)}. Bắt đầu file tiếp theo...",
                "success"
            )
            self._process_batch_item(self.batch_index)
        else:
            self._on_batch_all_finished()

    def _on_batch_all_finished(self):
        self.btn_send.setEnabled(True)
        self.btn_send.setText("🚀 GỬI YÊU CẦU XỬ LÝ (CHUYỂN SANG WORD)")
        self.progress_bar.setValue(100)
        self.progress_bar.setFormat("Hoàn tất xử lý 100%!")

        total_batch = len(self.batch_completed)
        if total_batch > 1:
            file_list_str = "\n".join([f"• {os.path.basename(f)} ➔ {os.path.basename(doc)}" for f, doc in self.batch_completed if doc])
            msg = (
                f"🎉 ĐÃ HOÀN TẤT CHUYỂN ĐỔI HÀNG ĐỢI {total_batch} FILES!\n\n"
                f"Toàn bộ file Word đã được lưu tại thư mục 'output/':\n{file_list_str}\n\n"
                f"Bạn có muốn mở thư mục kết quả ngay bây giờ không?"
            )
            reply = QMessageBox.question(
                self,
                "Hoàn tất xử lý hàng loạt",
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._open_output_folder()
        else:
            # Single file notification
            docx_path = self.last_docx_path
            tex_info = f"\n- File LaTeX (.tex): {os.path.basename(self.last_tex_path)}" if (self.last_tex_path and os.path.exists(self.last_tex_path)) else ""
            msg = f"Đã chuyển đổi xong tài liệu!\n- File Word: {os.path.basename(docx_path) if docx_path else 'Không tạo'}{tex_info}\n- Số hình nhận diện: {len(self.current_figures)} hình."
            if self.current_figures:
                reply = QMessageBox.question(
                    self,
                    "Hoàn tất chuyển đổi",
                    f"{msg}\n\nBạn có muốn mở cửa sổ 'Xem lại & chỉnh khung hình ảnh' ngay không?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self._show_review_dialog()
            else:
                QMessageBox.information(self, "Hoàn tất chuyển đổi", msg)

    def _on_error(self, err_msg: str):
        self.reocr_single_page_num = None
        self.log_viewer.append_log(f"Lỗi: {err_msg}", "error")
        if self.batch_index + 1 < len(self.batch_queue):
            reply = QMessageBox.question(
                self,
                "Lỗi xử lý file",
                f"File '{os.path.basename(self.last_file_path)}' bị lỗi: {err_msg}\n\nBạn có muốn tiếp tục xử lý các file còn lại trong hàng đợi không?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.batch_index += 1
                self._process_batch_item(self.batch_index)
                return

        self.btn_send.setEnabled(True)
        self.btn_send.setText("🚀 GỬI YÊU CẦU XỬ LÝ (CHUYỂN SANG WORD)")
        self._update_preview_display()
        QMessageBox.critical(self, "Lỗi xử lý", f"Đã xảy ra lỗi: {err_msg}")

    def _reocr_current_page(self):
        if not self.last_file_path or not os.path.exists(self.last_file_path) or not self.preview_page_list:
            return
        if self.worker and self.worker.isRunning():
            return

        p_num = self.preview_page_list[self.current_preview_page_idx]
        doc_dir = self.cache_manager.get_document_cache_dir(self.last_file_path)
        self.cache_manager.clear_page_cache(doc_dir, p_num)

        self.config["options"] = self._collect_ui_options()
        # Tạm tắt create_word trong worker lẻ vì _on_finished sẽ tổng hợp đủ mọi trang và rebuild Word
        worker_cfg = dict(self.config)
        worker_opts = dict(worker_cfg.get("options", {}))
        worker_opts["create_word"] = False
        worker_opts["export_tex"] = False
        worker_cfg["options"] = worker_opts

        self.reocr_single_page_num = p_num
        self.btn_send.setEnabled(False)
        self.btn_reocr_page.setEnabled(False)
        self.btn_save_edit_rebuild.setEnabled(False)
        self.btn_send.setText(f"⏳ ĐANG QUÉT LẠI TRANG {p_num}...")
        self.log_viewer.show()
        self.log_viewer.append_log(f"🔄 Bắt đầu xóa cache và quét lại Trang {p_num}...", "info")

        self.worker = OCRWorker(self.last_file_path, [p_num], worker_cfg, self.cache_manager)
        self.worker.log_signal.connect(self.log_viewer.append_log)
        self.worker.progress_signal.connect(self._on_progress)
        self.worker.page_completed_signal.connect(self._on_page_completed)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.error_signal.connect(self._on_error)
        self.worker.start()

    def _save_edited_text_and_rebuild(self):
        if not self.last_file_path or not self.preview_page_list:
            return
        if not self.btn_view_mode_page.isChecked():
            QMessageBox.information(
                self,
                "Chuyển sang chế độ Trang đang chọn",
                "Vui lòng chọn tab 'Trang đang chọn' để chỉnh sửa chính xác nội dung từng trang trước khi lưu!"
            )
            self.btn_view_mode_page.setChecked(True)
            return

        p_num = self.preview_page_list[self.current_preview_page_idx]
        edited_md = self.txt_result.toPlainText()

        if p_num in self.processed_pages_data:
            self.processed_pages_data[p_num]["markdown"] = edited_md

        if p_num in self.last_pages_processed:
            p_idx = self.last_pages_processed.index(p_num)
            if p_idx < len(self.last_markdown_pages):
                self.last_markdown_pages[p_idx] = edited_md

        # Lưu cập nhật vào cache để không mất khi mở lại
        try:
            doc_dir = self.cache_manager.get_document_cache_dir(self.last_file_path)
            existing = self.cache_manager.get_page_result(doc_dir, p_num) or {}
            existing["markdown"] = edited_md
            if "figures" not in existing:
                existing["figures"] = [f for f in self.current_figures if f.get("page_num") == p_num]
            self.cache_manager.save_page_result(doc_dir, p_num, existing)
        except Exception:
            pass

        self._rebuild_word_with_figures()

    def _open_word_file(self):
        if self.last_docx_path and os.path.exists(self.last_docx_path):
            os.startfile(self.last_docx_path)

    def _open_tex_file(self):
        if self.last_tex_path and os.path.exists(self.last_tex_path):
            os.startfile(self.last_tex_path)
        else:
            base_name = os.path.splitext(os.path.basename(self.last_file_path))[0] if self.last_file_path else ""
            candidate = os.path.join(app_path("output"), f"{base_name}_Converted.tex")
            if os.path.exists(candidate):
                self.last_tex_path = candidate
                os.startfile(candidate)
            else:
                QMessageBox.warning(self, "Chưa có file", "Chưa tìm thấy file .tex được xuất. Vui lòng chạy chuyển đổi trước!")

    def _open_output_folder(self):
        out_dir = app_path("output")
        os.makedirs(out_dir, exist_ok=True)
        os.startfile(out_dir)

    def _copy_tex_code(self):
        text = self.txt_result.toPlainText()
        if not text:
            QMessageBox.information(self, "Thông báo", "Chưa có nội dung văn bản nào để sao chép.")
            return
        from PyQt6.QtWidgets import QApplication
        QApplication.clipboard().setText(text)
        QMessageBox.information(
            self,
            "Đã sao chép mã TeX!",
            "Đã sao chép toàn bộ văn bản và mã công thức LaTeX vào Clipboard!\n\n"
            "👉 Cách dùng trong Word:\n"
            "1. Dán (Ctrl + V) vào tài liệu Word.\n"
            "2. Nhấn Ctrl + A để chọn toàn bộ văn bản.\n"
            "3. Nhấn tổ hợp phím Alt + \\ (Toggle TeX của MathType) để biến toàn bộ mã thành công thức MathType chuẩn!"
        )

    def _show_review_dialog(self):
        file_path = self.txt_file_path.text().strip() or self.last_file_path
        if not file_path or not os.path.exists(file_path):
            QMessageBox.information(self, "Thông báo", "Vui lòng chọn hoặc chuyển đổi một file tài liệu trước.")
            return

        doc_dir = self.cache_manager.get_document_cache_dir(file_path)
        fallback_img_path = os.path.join(doc_dir, "page_0001.png")

        pages = self.last_pages_processed
        if not pages and file_path.lower().endswith(".pdf"):
            try:
                pages = list(range(1, PDFProcessor.get_page_count(file_path) + 1))
            except Exception:
                pages = [1]
        elif not pages:
            pages = [1]

        dlg = ReviewDialog(
            figures_list=self.current_figures,
            page_image_path=fallback_img_path,
            parent=self,
            doc_dir=doc_dir,
            available_pages=pages,
            file_path=file_path,
            cache_manager=self.cache_manager,
            api_keys=self.config.get("api_keys", []),
            model=self.config.get("figure_model") or self.config.get("model", "gemini-4-hydrogen")
        )
        if dlg.exec() == ReviewDialog.DialogCode.Accepted:
            # User accepted review/adjustments, re-generate Word with selected/updated figures
            self.btn_review_images.setText(f"🖼 Xem lại & chỉnh hình ảnh ({len(self.current_figures)} hình)")
            self._rebuild_word_with_figures()

    def _rebuild_word_with_figures(self, silent: bool = False):
        """Re-synthesizes the Word document using the updated figures and crop selections without re-calling Gemini."""
        if not self.last_file_path or not self.last_markdown_pages:
            return

        base_name = os.path.splitext(os.path.basename(self.last_file_path))[0]
        out_dir = app_path("output")
        os.makedirs(out_dir, exist_ok=True)
        docx_path = os.path.join(out_dir, f"{base_name}_Converted.docx")

        # Build per-page image maps containing ONLY selected figures
        selected_maps = {}
        for fig in self.current_figures:
            p_num = fig.get("page_num", 1)
            if p_num not in selected_maps:
                selected_maps[p_num] = {}
            if fig.get("selected", True):
                selected_maps[p_num][fig["id"]] = fig["cropped_path"]

        is_tex_mode = self.chk_toggle_tex.isChecked() if hasattr(self, 'chk_toggle_tex') else False
        is_paper_saver = self.chk_compact_paper_saver.isChecked() if hasattr(self, 'chk_compact_paper_saver') else True
        wb = WordBuilder(
            font_name="Palatino Linotype" if is_paper_saver else "Times New Roman",
            font_size_pt=11.0 if is_paper_saver else 13.0,
            convert_to_omml=not is_tex_mode,
            toggle_tex_mode=is_tex_mode,
            format_multiple_choice=self.chk_format_mc.isChecked() if hasattr(self, 'chk_format_mc') else True,
            smart_layout=self.chk_smart_layout.isChecked() if hasattr(self, 'chk_smart_layout') else True,
            compact_paper_saver=is_paper_saver
        )
        first_page = self.last_markdown_pages[0].strip() if self.last_markdown_pages else ""
        if not (first_page.startswith("|") or first_page.startswith("#")):
            wb.add_header_title(f"TÀI LIỆU TOÁN HỌC: {base_name.upper()}")

        pages_to_build = self.last_pages_processed or list(range(1, len(self.last_markdown_pages) + 1))
        for idx, p_num in enumerate(pages_to_build):
            p_text = self.last_markdown_pages[idx] if idx < len(self.last_markdown_pages) else ""
            p_imgs = selected_maps.get(p_num, {})
            wb.add_page_content(p_num, p_text, p_imgs)
            if not is_paper_saver and idx < len(pages_to_build) - 1:
                wb.doc.add_page_break()

        try:
            wb.save(docx_path)
        except PermissionError:
            docx_path = os.path.join(out_dir, f"{base_name}_Converted_{time.strftime('%H%M%S')}.docx")
            wb.save(docx_path)

        self.last_docx_path = docx_path
        self.btn_open_word.setEnabled(True)

        # Cập nhật song song file LaTeX (.tex) nếu tùy chọn xuất LaTeX đang bật
        if hasattr(self, 'chk_export_tex') and self.chk_export_tex.isChecked():
            from core.latex_exporter import LatexExporter
            tex_path = LatexExporter.export_to_tex(
                base_name=base_name,
                all_markdown_pages=self.last_markdown_pages,
                per_page_image_maps=selected_maps,
                output_dir=out_dir
            )
            self.last_tex_path = tex_path
            self.btn_open_tex.setEnabled(True)

        if not silent:
            QMessageBox.information(
                self,
                "Cập nhật thành công",
                f"Đã cập nhật file Word & LaTeX thành công:\n{os.path.basename(docx_path)}"
            )
