import os
import io
import pymupdf as fitz
from PIL import Image
from typing import List, Optional


class PDFProcessor:
    @staticmethod
    def get_page_count(pdf_path: str) -> int:
        if pdf_path.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
            return 1
        with fitz.open(pdf_path) as doc:
            return len(doc)

    @staticmethod
    def get_pdf_page_count(pdf_path: str) -> int:
        return PDFProcessor.get_page_count(pdf_path)

    @staticmethod
    def is_scanned_page(page: fitz.Page) -> bool:
        """
        Phân loại thông minh trang PDF là Trang Scan/Ảnh chụp hay Trang PDF Điện Tử gốc (Vector).
        - Nếu text vector nhúng rất ít (< 45 ký tự có nghĩa) -> Trang Scan.
        - Hoặc nếu có ảnh raster nhúng chiếm > 45% diện tích trang -> Trang Scan (kể cả scan đã chạy OCR ngầm).
        """
        try:
            rect = page.rect
            page_area = max(1.0, float(rect.width * rect.height))

            raw_text = page.get_text("text") or ""
            clean_text = "".join(ch for ch in raw_text if not ch.isspace())

            max_img_coverage = 0.0
            total_img_coverage = 0.0
            for info in page.get_image_info():
                bbox = info.get("bbox")
                if bbox and len(bbox) == 4:
                    iw = max(0.0, float(bbox[2] - bbox[0]))
                    ih = max(0.0, float(bbox[3] - bbox[1]))
                    cov = (iw * ih) / page_area
                    max_img_coverage = max(max_img_coverage, cov)
                    total_img_coverage += cov

            # Có ảnh nền quét lớn phủ gần trang (dù có lớp OCR chìm hay không vẫn là trang scan)
            if max_img_coverage >= 0.45 or total_img_coverage >= 0.60:
                return True

            # Hầu như không có chữ vector
            if len(clean_text) < 45:
                return True

            return False
        except Exception:
            return True

    @staticmethod
    def render_page_to_image(
        pdf_path: str,
        page_number: int,
        dpi: int = 250,
        save_path: Optional[str] = None,
        enhance: bool = False,
        auto_rotate: bool = True,
        remove_stamps: bool = True,
        adaptive_dpi: bool = True
    ) -> Image.Image:
        """
        Kết xuất trang PDF (1-based) hoặc file ảnh sang PIL Image:
        - Tự động nhận diện Trang Scan để nâng lên 300 DPI (giữ nét mũ/chỉ số nhỏ) và chạy OpenCV làm sạch.
        - Với PDF điện tử gốc (Vector), kết xuất thẳng 250 DPI sắc nét, bỏ qua tẩy nền không cần thiết.
        """
        from core.image_preprocessor import ImagePreprocessor

        if pdf_path.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
            with Image.open(pdf_path) as raw_im:
                img = raw_im.convert("RGB")
            # Tự động phát hiện và nắn góc chụp phối cảnh (Dewarp) nếu là ảnh chụp điện thoại
            img = ImagePreprocessor.dewarp_pil_photo(img)
            if enhance:
                img, _ = ImagePreprocessor.enhance_page(
                    img,
                    deskew=True,
                    whiten=True,
                    auto_rotate=auto_rotate,
                    remove_stamps=remove_stamps,
                    trim_borders=True
                )
            elif auto_rotate:
                cv_img = ImagePreprocessor.pil_to_cv2(img)
                cv_img, _ = ImagePreprocessor.detect_and_fix_orientation(cv_img)
                img = ImagePreprocessor.cv2_to_pil(cv_img)

            if save_path:
                os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
                img.save(save_path, "PNG", optimize=True)
            return img

        with fitz.open(pdf_path) as doc:
            if page_number < 1 or page_number > len(doc):
                raise ValueError(f"Trang {page_number} không hợp lệ (tổng số trang: {len(doc)})")

            page = doc.load_page(page_number - 1)
            scanned = PDFProcessor.is_scanned_page(page)

            # Trang scan thực sự -> tăng DPI lên 300 để không nhòe số mũ/chỉ số nhỏ
            effective_dpi = max(dpi, 300) if (adaptive_dpi and scanned) else dpi
            zoom = effective_dpi / 72.0
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            with Image.open(io.BytesIO(pix.tobytes("png"))) as pil_raw:
                img = pil_raw.convert("RGB")

            # Với trang PDF điện tử gốc (Vector), tự động quét & xóa sạch watermark (tên miền, chữ chéo bán trong suốt)
            # mà không làm mờ nét chữ vector hay ảnh hưởng đến hình 3D/ảnh chụp minh họa
            if (not scanned) and remove_stamps:
                cv_digital = ImagePreprocessor.pil_to_cv2(img)
                cv_digital, wm_removed = ImagePreprocessor.clean_digital_pdf_watermarks(page, cv_digital, zoom)
                if wm_removed:
                    img = ImagePreprocessor.cv2_to_pil(cv_digital)

        # Chỉ áp dụng tẩy nền / khử dấu / xoay nghiêng khi là trang Scan (tránh làm gai chữ PDF vector gốc)
        if scanned:
            if enhance:
                img, _ = ImagePreprocessor.enhance_page(
                    img,
                    deskew=True,
                    whiten=True,
                    auto_rotate=auto_rotate,
                    remove_stamps=remove_stamps,
                    trim_borders=True
                )
            elif auto_rotate:
                cv_img = ImagePreprocessor.pil_to_cv2(img)
                cv_img, _ = ImagePreprocessor.detect_and_fix_orientation(cv_img)
                img = ImagePreprocessor.cv2_to_pil(cv_img)

        # Tự động cắt bỏ nửa trắng rỗng nếu trang PDF khổ ngang dạng Booklet chỉ in 1 nửa (vd Trang 1 Booklet)
        img, _ = ImagePreprocessor.trim_empty_booklet_half(img)

        if save_path:
            os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
            img.save(save_path, "PNG", optimize=True)

        return img

    @staticmethod
    def split_pdf(pdf_path: str, output_dir: str, pages_per_chunk: int = 30) -> List[str]:
        """
        Splits a large PDF into smaller PDF files of `pages_per_chunk` pages each.
        Returns a list of created file paths.
        """
        os.makedirs(output_dir, exist_ok=True)
        created_files = []
        chunk_idx = 1

        with fitz.open(pdf_path) as doc:
            total_pages = len(doc)
            base_name = os.path.splitext(os.path.basename(pdf_path))[0]

            for start_page in range(0, total_pages, pages_per_chunk):
                end_page = min(start_page + pages_per_chunk, total_pages)
                new_doc = fitz.open()
                new_doc.insert_pdf(doc, from_page=start_page, to_page=end_page - 1)

                output_filename = f"{base_name}_Phan_{chunk_idx:02d}_(Trang_{start_page+1}-{end_page}).pdf"
                output_path = os.path.join(output_dir, output_filename)
                new_doc.save(output_path)
                new_doc.close()
                created_files.append(output_path)
                chunk_idx += 1

        return created_files

    @staticmethod
    def parse_page_ranges(range_str: str, total_pages: int) -> List[int]:
        """
        Parses strings like "1-30, 35, 40-50" into a sorted list of unique 1-based page numbers.
        If empty or "all", returns all pages [1..total_pages].
        """
        if not range_str or range_str.strip().lower() in ["all", "tất cả"]:
            return list(range(1, total_pages + 1))

        pages = set()
        parts = range_str.split(",")
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                try:
                    start_str, end_str = part.split("-", 1)
                    start = int(start_str.strip())
                    end = int(end_str.strip())
                    if start > end:
                        start, end = end, start
                    for p in range(start, end + 1):
                        if 1 <= p <= total_pages:
                            pages.add(p)
                except ValueError:
                    pass
            else:
                try:
                    p = int(part)
                    if 1 <= p <= total_pages:
                        pages.add(p)
                except ValueError:
                    pass

        result = sorted(list(pages))
        return result if result else list(range(1, total_pages + 1))
