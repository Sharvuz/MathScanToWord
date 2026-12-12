import cv2
import numpy as np
from PIL import Image
from typing import Optional, Tuple


class ImagePreprocessor:
    """
    Bộ tiền xử lý thị giác máy tính chuyên sâu cho Sách & Đề thi Toán/KHTN Scan:
    - Tự động cắt/tẩy viền đen photocopy & bóng mép máy scan (trim_scanner_borders)
    - Tự động khử con dấu đỏ trường học & bút mực màu đè lên chữ đen (remove_color_stamps_and_watermarks)
    - Tẩy trắng nền giấy ố vàng, khử bóng gáy sách kèm bảo toàn nét mờ CLAHE (whiten_background)
    - Xoay dựng đứng trang bị quét ngang 90°/270° và nắn thẳng góc nghiêng nhỏ (deskew)
    - Nắn phẳng ảnh chụp điện thoại nghiêng phối cảnh 4 đỉnh (dewarp_pil_photo)
    """

    @staticmethod
    def pil_to_cv2(pil_img: Image.Image) -> np.ndarray:
        return cv2.cvtColor(np.array(pil_img.convert("RGB")), cv2.COLOR_RGB2BGR)

    @staticmethod
    def cv2_to_pil(cv_img: np.ndarray) -> Image.Image:
        return Image.fromarray(cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB))

    @classmethod
    def trim_scanner_borders(cls, cv_img: np.ndarray) -> np.ndarray:
        """
        Tự động phát hiện và tẩy trắng các dải viền đen đặc ở 4 mép trang do nắp máy photocopy/máy scan tạo ra.
        Giúp thuật toán Otsu, tính góc nghiêng (Deskew), nhận diện 2 cột và cắt hình không bị nhiễu bởi vệt đen mép giấy.
        """
        h, w = cv_img.shape[:2]
        if h < 120 or w < 120:
            return cv_img

        out = cv_img.copy()
        gray = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY) if len(out.shape) == 3 else out
        white_val = (255, 255, 255) if len(out.shape) == 3 else 255

        max_top = int(h * 0.035)
        max_bot = int(h * 0.035)
        max_left = int(w * 0.035)
        max_right = int(w * 0.035)

        # Top margin scan bar
        cut_t = 0
        for y in range(max_top):
            if np.mean(gray[y, :] < 115) > 0.58:
                cut_t = y + 1
            elif cut_t > 0 and np.mean(gray[y, :] < 150) > 0.45:
                cut_t = y + 1
            else:
                if cut_t > 0:
                    break
        if cut_t > 0:
            out[:min(h, cut_t + 2), :] = white_val

        # Bottom margin scan bar
        cut_b = 0
        for offset in range(max_bot):
            y = h - 1 - offset
            if np.mean(gray[y, :] < 115) > 0.58:
                cut_b = offset + 1
            elif cut_b > 0 and np.mean(gray[y, :] < 150) > 0.45:
                cut_b = offset + 1
            else:
                if cut_b > 0:
                    break
        if cut_b > 0:
            out[max(0, h - cut_b - 2):, :] = white_val

        # Left margin scan bar
        cut_l = 0
        for x in range(max_left):
            if np.mean(gray[:, x] < 115) > 0.58:
                cut_l = x + 1
            elif cut_l > 0 and np.mean(gray[:, x] < 150) > 0.45:
                cut_l = x + 1
            else:
                if cut_l > 0:
                    break
        if cut_l > 0:
            out[:, :min(w, cut_l + 2)] = white_val

        # Right margin scan bar
        cut_r = 0
        for offset in range(max_right):
            x = w - 1 - offset
            if np.mean(gray[:, x] < 115) > 0.58:
                cut_r = offset + 1
            elif cut_r > 0 and np.mean(gray[:, x] < 150) > 0.45:
                cut_r = offset + 1
            else:
                if cut_r > 0:
                    break
        if cut_r > 0:
            out[:, max(0, w - cut_r - 2):] = white_val

        return out

    @classmethod
    def remove_color_stamps_and_watermarks(cls, cv_img: np.ndarray) -> np.ndarray:
        """
        Khử con dấu đỏ trường học ("ĐỀ CHÍNH THỨC") và watermark màu cam/hồng nhạt đè lên chữ toán học,
        nhưng CẨN TRỌNG giữ lại các đường đồ thị/hình vẽ màu xanh dương, xanh lá hoặc nét đậm!
        """
        if len(cv_img.shape) != 3:
            return cv_img

        hsv = cv2.cvtColor(cv_img, cv2.COLOR_BGR2HSV)
        h_ch, s_ch, v_ch = cv2.split(hsv)

        # 1. Mực con dấu mộc đỏ / hồng đỏ (Hue 0..16 hoặc 163..180) có độ sáng > 85 (bảo vệ chữ đen V <= 85 bên dưới)
        is_red_hue = (h_ch <= 16) | (h_ch >= 163)
        red_stamp_mask = is_red_hue & (s_ch >= 58) & (v_ch > 85)

        # 2. Watermark chìm màu cam phấn / hồng phấn / vàng nhạt rất sáng trên nền giấy (V >= 205, S vừa phải 18..115)
        is_warm_pastel_wm = ((h_ch <= 28) | (h_ch >= 155)) & (s_ch >= 18) & (s_ch <= 115) & (v_ch >= 205)

        combined_mask = red_stamp_mask | is_warm_pastel_wm
        if not np.any(combined_mask):
            return cv_img

        out = cv_img.copy()
        out[combined_mask] = (254, 254, 254)
        return out

    @classmethod
    def clean_digital_pdf_watermarks(cls, page, cv_img: np.ndarray, zoom: float) -> Tuple[np.ndarray, bool]:
        """
        Nhận diện & xóa chính xác watermark trên trang PDF điện tử (Vector/Digital PDF) mà KHÔNG làm mờ chữ
        vector hay ảnh hưởng đến hình khối 3D tô màu / ảnh chụp minh họa trong đề:
        1. Xóa dòng chữ tên miền / website quảng cáo ở lề trên/dưới (vd: VIETMATHS.NET, *.com, *.net, *.vn)
           hoặc dòng chữ watermark xoay chéo ngang trang.
        2. Xóa các nhóm đối tượng đồ họa vector bán trong suốt (fill_opacity < 0.88) hoặc màu phấn nhạt
           trải chéo trên diện rộng trang giấy, đồng thời khôi phục độ đen sắc nét cho chữ toán nằm bên dưới.
        """
        if len(cv_img.shape) != 3:
            return cv_img, False

        out = cv_img.copy()
        changed = False
        ph, pw = out.shape[:2]
        rect = page.rect
        page_w = max(1.0, float(rect.width))
        page_h = max(1.0, float(rect.height))

        domain_terms = (
            ".net", ".com", ".vn", ".org", "http://", "https://", "www.",
            "vietmaths", "toanmath", "thuvienhoclieu", "tailieutoan", "loigiaihay", "vietjack"
        )

        # A. Quét text spans tìm tên miền lề trang & chữ watermark xoay nghiêng
        try:
            tdict = page.get_text("dict")
            for b in tdict.get("blocks", []):
                if b.get("type") != 0:
                    continue
                for line in b.get("lines", []):
                    dir_v = line.get("dir", (1.0, 0.0))
                    lbbox = line.get("bbox", (0, 0, 0, 0))
                    spans = line.get("spans", [])
                    ltxt = "".join(s.get("text", "") for s in spans).strip()
                    if not ltxt:
                        continue
                    low_txt = ltxt.lower()
                    is_margin = (lbbox[3] < page_h * 0.075) or (lbbox[1] > page_h * 0.925)
                    is_domain = any(term in low_txt for term in domain_terms)
                    max_font_sz = max((float(s.get("size", 0)) for s in spans), default=0.0)
                    has_light_color = any(s.get("color", 0) not in (0, 0x000000) for s in spans)
                    is_diagonal_wm = abs(float(dir_v[1])) > 0.18 and (
                        max_font_sz >= 18.0 or is_domain or has_light_color
                    )

                    if (is_margin and is_domain and len(ltxt) <= 60) or is_diagonal_wm:
                        x0 = max(0, int(lbbox[0] * zoom) - 3)
                        y0 = max(0, int(lbbox[1] * zoom) - 3)
                        x1 = min(pw, int(np.ceil(lbbox[2] * zoom)) + 3)
                        y1 = min(ph, int(np.ceil(lbbox[3] * zoom)) + 3)
                        roi = out[y0:y1, x0:x1]
                        if roi.size > 0:
                            if is_margin and not is_diagonal_wm:
                                out[y0:y1, x0:x1] = (255, 255, 255)
                            else:
                                roi_gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
                                roi[roi_gray > 105] = (255, 255, 255)
                            changed = True
        except Exception:
            pass

        # B. Quét vector drawings tìm chữ/logo watermark chìm bán trong suốt trải rộng trên trang
        try:
            drawings = page.get_drawings()
            color_groups = {}
            for d in drawings:
                fc = d.get("fill")
                fo = d.get("fill_opacity")
                drect = d.get("rect")
                if not fc or not drect or len(fc) != 3:
                    continue
                max_c = max(fc)
                min_c = min(fc)
                is_translucent = (fo is not None and 0.02 < fo < 0.88)
                is_pastel = (max_c >= 0.78 and min_c >= 0.30 and (max_c - min_c) >= 0.08 and d.get("color") is None)
                is_light_gray_wm = (fo is not None and fo < 0.85 and min_c >= 0.50) or (
                    max_c >= 0.72 and min_c >= 0.72 and (max_c - min_c) < 0.05 and d.get("color") is None
                )
                if is_translucent or is_pastel or is_light_gray_wm:
                    key = (
                        round(float(fc[0]), 2),
                        round(float(fc[1]), 2),
                        round(float(fc[2]), 2),
                        round(float(fo) if fo is not None else 1.0, 2)
                    )
                    color_groups.setdefault(key, []).append(drect)

            for key, rects in color_groups.items():
                ux0 = min(r.x0 for r in rects)
                uy0 = min(r.y0 for r in rects)
                ux1 = max(r.x1 for r in rects)
                uy1 = max(r.y1 for r in rects)
                span_w = (ux1 - ux0) / page_w
                span_h = (uy1 - uy0) / page_h

                # Chỉ xóa khi nhóm watermark trải rộng trên trang (bảo vệ tuyệt đối hình học 3D có tô mặt phẳng cục bộ!)
                if (len(rects) >= 4 and span_w >= 0.28 and span_h >= 0.18) or (span_w >= 0.45 and span_h >= 0.30):
                    r_f, g_f, b_f, fo_f = key
                    alpha = fo_f if fo_f < 1.0 else 1.0
                    exp_r = int((alpha * r_f + (1.0 - alpha) * 1.0) * 255)
                    exp_g = int((alpha * g_f + (1.0 - alpha) * 1.0) * 255)
                    exp_b = int((alpha * b_f + (1.0 - alpha) * 1.0) * 255)
                    target_bgr = np.array([exp_b, exp_g, exp_r], dtype=np.int16)

                    for r in rects:
                        x0 = max(0, int(r.x0 * zoom) - 4)
                        y0 = max(0, int(r.y0 * zoom) - 4)
                        x1 = min(pw, int(np.ceil(r.x1 * zoom)) + 4)
                        y1 = min(ph, int(np.ceil(r.y1 * zoom)) + 4)
                        roi = out[y0:y1, x0:x1]
                        if roi.size == 0:
                            continue
                        diff = np.max(np.abs(roi.astype(np.int16) - target_bgr), axis=2)
                        wm_bg_mask = diff <= 48
                        if np.any(wm_bg_mask):
                            roi[wm_bg_mask] = (255, 255, 255)
                            changed = True

                        # Khôi phục nét mực đen bị lớp watermark bán trong suốt phủ mờ lên trên
                        if alpha < 0.88:
                            ink_bgr = np.array(
                                [int(alpha * b_f * 255), int(alpha * g_f * 255), int(alpha * r_f * 255)],
                                dtype=np.int16
                            )
                            ink_diff = np.max(np.abs(roi.astype(np.int16) - ink_bgr), axis=2)
                            overlapped_ink = (ink_diff <= 55) & (~wm_bg_mask)
                            if np.any(overlapped_ink):
                                roi_f = roi.astype(np.float32)
                                wm_f = np.array([b_f * 255.0, g_f * 255.0, r_f * 255.0], dtype=np.float32)
                                restored = np.clip(
                                    (roi_f - alpha * wm_f) / max(0.15, 1.0 - alpha), 0, 255
                                ).astype(np.uint8)
                                roi[overlapped_ink] = restored[overlapped_ink]
                                changed = True
        except Exception:
            pass

        return out, changed

    @classmethod
    def whiten_background(cls, cv_img: np.ndarray) -> np.ndarray:
        """
        Tẩy trắng nền giấy ố vàng, bóng đổ điện thoại và làm mờ chữ in mặt sau thấm sang (bleed-through),
        NHƯNG không dùng CLAHE quá mạnh tránh làm đen đặc các chữ watermark xám chìm (như 'THCS Lạc Long Quân')
        và vẫn giữ nguyên độ nét của các nhãn số đo mảnh trong hình vẽ.
        """
        is_color = (len(cv_img.shape) == 3)
        if is_color:
            lab = cv2.cvtColor(cv_img, cv2.COLOR_BGR2LAB)
            l, a, b = cv2.split(lab)
            gray = l
        else:
            gray = cv_img

        h, w = gray.shape[:2]

        # Downscale to ~800px width for fast background illumination estimation (< 20ms)
        scale = 800.0 / max(w, 800)
        if scale < 1.0:
            small_gray = cv2.resize(gray, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        else:
            small_gray = gray

        sh, sw = small_gray.shape[:2]
        k_size = max(25, (min(sh, sw) // 28) | 1)  # must be odd
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size))

        # Morphological closing estimates local paper illumination surface
        bg_small = cv2.morphologyEx(small_gray, cv2.MORPH_CLOSE, kernel)
        bg_small = cv2.GaussianBlur(bg_small, (k_size, k_size), 0)

        if scale < 1.0:
            bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR)
        else:
            bg = bg_small

        # Illumination division: (gray / bg) * 255 -> paper becomes ~245..255 uniformly
        bg = np.maximum(bg, 1)
        norm_div = cv2.divide(gray, bg, scale=255.0)

        # Balanced tone curve:
        # - Bleed-through from back side (>= 228) -> pure white 255
        # - Deep printed text (<= 46) -> crisp black 0
        # - Mid-high grey diagonal watermarks stay light grey rather than turning pitch black,
        #   while thin diagram lines & fraction bars stay sharp and legible.
        lut = np.zeros(256, dtype=np.uint8)
        for i in range(256):
            if i >= 228:
                lut[i] = 255
            elif i <= 46:
                lut[i] = 0
            else:
                t = (i - 46) / (228.0 - 46.0)
                lut[i] = int(np.clip(np.power(t, 0.84) * 255.0, 0, 255))

        enhanced_gray = cv2.LUT(norm_div, lut)

        # Subtle unsharp masking for crisp math & geometry
        blurred = cv2.GaussianBlur(enhanced_gray, (0, 0), 1.25)
        sharpened = cv2.addWeighted(enhanced_gray, 1.24, blurred, -0.24, 0)

        if is_color:
            white_bg_mask = sharpened >= 242
            a_clean = a.copy()
            b_clean = b.copy()
            a_clean[white_bg_mask] = 128
            b_clean[white_bg_mask] = 128
            enhanced_lab = cv2.merge([sharpened, a_clean, b_clean])
            return cv2.cvtColor(enhanced_lab, cv2.COLOR_LAB2BGR)
        else:
            return sharpened

    @classmethod
    def enhance_document_contrast(cls, cv_img: np.ndarray) -> np.ndarray:
        """Alias tương thích cho pipeline làm sạch nền và tăng độ tương phản tài liệu."""
        cleaned = cls.trim_scanner_borders(cv_img)
        return cls.whiten_background(cleaned)

    @classmethod
    def estimate_skew_angle(cls, cv_img: np.ndarray) -> float:
        """
        Fast and robust text orientation angle detection.
        Downscales for high speed, detects horizontal text line contours,
        and computes median orientation angle.
        """
        if len(cv_img.shape) == 3:
            gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
        else:
            gray = cv_img

        w = gray.shape[1]
        scale = 1000.0 / max(w, 1000)
        if scale < 1.0:
            small_gray = cv2.resize(gray, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        else:
            small_gray = gray

        sw = small_gray.shape[1]
        thresh = cv2.threshold(small_gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]

        # Dilate horizontally to connect text characters into lines
        kernel_w = max(15, int(sw * 0.025))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, 3))
        dilated = cv2.dilate(thresh, kernel, iterations=1)

        contours, _ = cv2.findContours(dilated, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

        angles = []
        for c in contours:
            if cv2.contourArea(c) < 150:
                continue
            rect = cv2.minAreaRect(c)
            (rw, rh) = rect[1]
            if rw < 30 or rh < 6:
                continue

            angle = rect[2]
            # Normalize angle to range [-45, 45]
            if angle < -45:
                angle = -(90 + angle)
            elif angle > 45:
                angle = 90 - angle
            else:
                angle = -angle

            if abs(angle) <= 15.0:
                angles.append(angle)

        if not angles:
            return 0.0

        return float(np.median(angles))

    @classmethod
    def detect_and_fix_orientation(cls, cv_img: np.ndarray) -> Tuple[np.ndarray, int]:
        """
        Tự động phát hiện hướng trang scan bị xoay dọc/ngang (90°, 180°, 270°).
        Sử dụng phân tích hướng các dải dòng văn bản (morphological text line linking)
        và mật độ lề để tự động xoay thẳng đứng (Upright) trước khi gửi cho AI.
        Trả về (upright_cv_img, rotated_degrees).
        """
        h, w = cv_img.shape[:2]
        scale = 1000.0 / max(h, 1)
        img_std = cv2.resize(cv_img, (max(10, int(w * scale)), 1000), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(img_std, cv2.COLOR_BGR2GRAY) if len(img_std.shape) == 3 else img_std
        thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]

        # 1. Đếm dải dòng chữ ngang
        kh = cv2.getStructuringElement(cv2.MORPH_RECT, (35, 3))
        dil_h = cv2.dilate(thresh, kh, iterations=1)
        cnts_h, _ = cv2.findContours(dil_h, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        long_h = sum(1 for c in cnts_h if cv2.boundingRect(c)[2] > cv2.boundingRect(c)[3] * 2.8 and cv2.boundingRect(c)[2] > 60)

        # 2. Đếm dải dòng chữ dọc
        kv = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 35))
        dil_v = cv2.dilate(thresh, kv, iterations=1)
        cnts_v, _ = cv2.findContours(dil_v, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        long_v = sum(1 for c in cnts_v if cv2.boundingRect(c)[3] > cv2.boundingRect(c)[2] * 2.8 and cv2.boundingRect(c)[3] > 60)

        if long_v >= 15 and long_v > long_h * 1.8:
            test_ccw = cv2.rotate(thresh, cv2.ROTATE_90_COUNTERCLOCKWISE)
            th_h, th_w = test_ccw.shape
            left_d = np.sum(test_ccw[:, :int(th_w * 0.25)])
            right_d = np.sum(test_ccw[:, int(th_w * 0.75):])
            ratio_ccw = left_d / max(1.0, right_d)

            if ratio_ccw >= 0.95:
                return cv2.rotate(cv_img, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
            else:
                return cv2.rotate(cv_img, cv2.ROTATE_90_CLOCKWISE), 90

        return cv_img, 0

    @classmethod
    def deskew(cls, cv_img: np.ndarray, angle: Optional[float] = None) -> Tuple[np.ndarray, float]:
        """Rotates the image straight around its center."""
        if angle is None:
            angle = cls.estimate_skew_angle(cv_img)

        # Skip rotation if angle is tiny (< 0.25 deg) to prevent resampling blur
        if abs(angle) < 0.25:
            return cv_img, 0.0

        h, w = cv_img.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, -angle, 1.0)
        rotated = cv2.warpAffine(
            cv_img, M, (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(255, 255, 255) if len(cv_img.shape) == 3 else 255
        )
        return rotated, angle

    @classmethod
    def enhance_page(
        cls,
        pil_img: Image.Image,
        deskew: bool = True,
        whiten: bool = True,
        auto_rotate: bool = True,
        remove_stamps: bool = True,
        trim_borders: bool = True
    ) -> Tuple[Image.Image, float]:
        """
        Quy trình làm sạch toàn diện cho một trang PDF Scan / Ảnh chụp đề thi:
        1. Cắt bỏ viền đen dày ở mép trang photocopy (trim_scanner_borders)
        2. Phát hiện và dựng thẳng trang bị quét xoay ngang 90°/270°
        3. Khử con dấu mộc đỏ trường học đè lên công thức (giữ nguyên chữ đen & đồ thị màu khác)
        4. Tẩy trắng nền giấy ố vàng, khử bóng gáy sách kèm bảo toàn nét mờ (CLAHE)
        5. Cân chỉnh góc nghiêng nhỏ (sub-degree deskew)
        """
        cv_img = cls.pil_to_cv2(pil_img)
        rot_deg = 0

        if trim_borders:
            cv_img = cls.trim_scanner_borders(cv_img)

        if auto_rotate:
            cv_img, rot_deg = cls.detect_and_fix_orientation(cv_img)

        if remove_stamps:
            cv_img = cls.remove_color_stamps_and_watermarks(cv_img)

        if whiten:
            cv_img = cls.whiten_background(cv_img)

        detected_angle = float(rot_deg)
        if deskew:
            cv_img, fine_angle = cls.deskew(cv_img)
            detected_angle += fine_angle

        return cls.cv2_to_pil(cv_img), detected_angle

    @classmethod
    def detect_two_column_layout(cls, cv_img: np.ndarray) -> Tuple[bool, Optional[int]]:
        """
        Detects if a scanned document page has a two-column vertical layout.
        Uses vertical divider line detection and vertical projection gutter analysis.
        Returns: (is_two_column, split_x_in_original_coords)
        """
        h, w = cv_img.shape[:2]
        if w < 300 or h < 300:
            return False, None

        scale = 800.0 / float(w)
        sw = 800
        sh = int(h * scale)
        small = cv2.resize(cv_img, (sw, sh), interpolation=cv2.INTER_AREA)

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if len(small.shape) == 3 else small
        thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]

        # Ignore top 8% (headers) and bottom 8% (footers)
        y_start = int(sh * 0.08)
        y_end = int(sh * 0.92)
        roi_thresh = thresh[y_start:y_end, :]
        roi_h = y_end - y_start

        cx_min = int(sw * 0.35)
        cx_max = int(sw * 0.65)

        # 1. Check for explicit vertical divider line
        vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 35))
        vert_lines = cv2.morphologyEx(roi_thresh[:, cx_min:cx_max], cv2.MORPH_OPEN, vert_kernel)
        col_sums_lines = np.sum(vert_lines, axis=0) / 255.0

        max_line_len = np.max(col_sums_lines) if len(col_sums_lines) > 0 else 0
        if max_line_len >= roi_h * 0.35:
            best_rel_x = int(np.argmax(col_sums_lines))
            split_x_small = cx_min + best_rel_x
            split_x_orig = int(split_x_small / scale)
            return True, split_x_orig

        # 2. Check for vertical whitespace gutter
        word_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))
        dilated_text = cv2.dilate(roi_thresh, word_kernel, iterations=1)

        vert_proj = np.sum(dilated_text > 0, axis=0)

        left_density = np.mean(vert_proj[int(sw * 0.10) : cx_min])
        right_density = np.mean(vert_proj[cx_max : int(sw * 0.90)])

        if left_density < roi_h * 0.12 or right_density < roi_h * 0.12:
            return False, None

        central_proj = vert_proj[cx_min:cx_max]
        min_val = np.min(central_proj)

        avg_density = (left_density + right_density) / 2.0
        if min_val < max(5, roi_h * 0.05) and min_val < avg_density * 0.25:
            gutter_mask = (central_proj <= min_val + roi_h * 0.03)
            gutter_width = np.sum(gutter_mask)
            if gutter_width >= 8:
                gutter_indices = np.where(gutter_mask)[0]
                center_gutter_rel = int(np.median(gutter_indices))
                split_x_small = cx_min + center_gutter_rel
                split_x_orig = int(split_x_small / scale)
                return True, split_x_orig

        return False, None

    @classmethod
    def split_two_columns(
        cls,
        pil_img: Image.Image,
        split_x: Optional[int] = None,
        overlap_px: int = 10
    ) -> Tuple[Image.Image, Image.Image, int]:
        w, h = pil_img.size
        if split_x is None:
            cv_img = cls.pil_to_cv2(pil_img)
            is_2col, detected_split_x = cls.detect_two_column_layout(cv_img)
            split_x = detected_split_x if (is_2col and detected_split_x) else (w // 2)

        split_x = max(int(w * 0.30), min(int(w * 0.70), split_x))

        left_box = (0, 0, min(w, split_x + overlap_px), h)
        left_img = pil_img.crop(left_box)

        right_box = (max(0, split_x - overlap_px), 0, w, h)
        right_img = pil_img.crop(right_box)

        return left_img, right_img, split_x

    @staticmethod
    def order_points(pts: np.ndarray) -> np.ndarray:
        rect = np.zeros((4, 2), dtype="float32")
        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]
        rect[2] = pts[np.argmax(s)]

        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)]
        rect[3] = pts[np.argmax(diff)]
        return rect

    @classmethod
    def four_point_transform(cls, image: np.ndarray, pts: np.ndarray) -> np.ndarray:
        rect = cls.order_points(pts)
        (tl, tr, br, bl) = rect

        width_a = np.sqrt(((br[0] - bl[0]) ** 2) + ((br[1] - bl[1]) ** 2))
        width_b = np.sqrt(((tr[0] - tl[0]) ** 2) + ((tr[1] - tl[1]) ** 2))
        max_width = max(int(width_a), int(width_b))

        height_a = np.sqrt(((tr[0] - br[0]) ** 2) + ((tr[1] - br[1]) ** 2))
        height_b = np.sqrt(((tl[0] - bl[0]) ** 2) + ((tl[1] - bl[1]) ** 2))
        max_height = max(int(height_a), int(height_b))

        dst = np.array([
            [0, 0],
            [max_width - 1, 0],
            [max_width - 1, max_height - 1],
            [0, max_height - 1]
        ], dtype="float32")

        M = cv2.getPerspectiveTransform(rect, dst)
        warped = cv2.warpPerspective(image, M, (max_width, max_height), flags=cv2.INTER_LINEAR)
        return warped

    @classmethod
    def trim_empty_booklet_half(cls, pil_img: Image.Image) -> Tuple[Image.Image, bool]:
        """
        Tự động phát hiện trang PDF khổ ngang dạng Booklet (2 trang ghép ngang A3/A4 ngang)
        nhưng một nửa trang (trái hoặc phải) hoàn toàn trống trắng (ví dụ Trang bìa/Trang 1 Booklet).
        Tự động cắt bỏ nửa trắng rỗng để giữ trọn độ phân giải sắc nét cho nửa trang có đề thi.
        """
        w, h = pil_img.size
        if w < int(h * 1.22) or w < 600 or h < 400:
            return pil_img, False

        gray = np.array(pil_img.convert("L"))
        # Bỏ qua 5% mép sát biên để không bị nhiễu bởi đường kẻ khung nếu có
        my0, my1 = int(h * 0.05), int(h * 0.95)
        left_half = gray[my0:my1, int(w * 0.03):int(w * 0.47)]
        right_half = gray[my0:my1, int(w * 0.53):int(w * 0.97)]

        left_ink = float(np.mean(left_half < 210))
        right_ink = float(np.mean(right_half < 210))

        # Một bên gần như trắng tinh (< 0.12% mực) và bên kia có nội dung đề thi rõ ràng (> 0.8% mực)
        if left_ink < 0.0012 and right_ink >= 0.008:
            cut_x = max(0, int(w * 0.485))
            return pil_img.crop((cut_x, 0, w, h)), True
        if right_ink < 0.0012 and left_ink >= 0.008:
            cut_x = min(w, int(w * 0.515))
            return pil_img.crop((0, 0, cut_x, h)), True

        return pil_img, False

    @classmethod
    def detect_and_dewarp_page(cls, cv_img: np.ndarray) -> Tuple[bool, np.ndarray]:
        """
        Tách trang giấy đề thi trắng chụp trên mặt bàn tối / có vật dụng xung quanh (vở, bút, hộp bút, ngón tay):
        1. Kiểm tra độ tương phản giữa biên ảnh và vùng trung tâm để chỉ kích hoạt khi thực sự có nền bàn ngoài giấy.
        2. Phân vùng mặt giấy trắng liên thông, lấp kín chữ/bóng râm nội bộ và dùng MORPH_OPEN + lọc tỉ lệ hàng/cột
           để cắt đứt cầu phản quang nối sang quyển vở hoặc vật thể lân cận.
        3. Phủ trắng tinh 100% vùng ngoài trang giấy, xoay chỉnh góc nghiêng nhẹ và cắt khung sát mép giấy
           với khoảng đệm an toàn để KHÔNG BAO GIỜ cắt lẹm vào dòng chữ ở góc giấy bị cong/quăn.
        """
        h, w = cv_img.shape[:2]
        if h < 200 or w < 200:
            return False, cv_img

        scale = 800.0 / float(max(h, w))
        if scale < 1.0:
            small = cv2.resize(cv_img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        else:
            small = cv_img.copy()
            scale = 1.0

        sh, sw = small.shape[:2]
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if len(small.shape) == 3 else small.copy()

        # So sánh độ sáng viền ngoài 3% với vùng giấy trung tâm
        b_mask = np.zeros((sh, sw), dtype=bool)
        bw_px, bh_px = max(4, int(sw * 0.03)), max(4, int(sh * 0.03))
        b_mask[:bh_px, :] = True
        b_mask[-bh_px:, :] = True
        b_mask[:, :bw_px] = True
        b_mask[:, -bw_px:] = True
        border_pixels = gray[b_mask]

        center_roi = gray[int(sh * 0.25):int(sh * 0.75), int(sw * 0.25):int(sw * 0.75)]
        paper_bright = float(np.percentile(center_roi, 82))
        border_med = float(np.median(border_pixels))
        dark_border_ratio = float(np.mean(border_pixels < (paper_bright - 38)))

        # Nếu ảnh vốn đã là trang tài liệu nền sáng (không có mặt bàn tối bao quanh) -> giữ nguyên
        if dark_border_ratio < 0.25 and border_med > paper_bright - 30:
            return False, cv_img

        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        otsu_t, _ = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        t_val = min(float(otsu_t), paper_bright - 62.0)
        t_val = max(t_val, border_med + 18.0)
        raw_mask = (blur >= t_val).astype(np.uint8) * 255

        # Lấp đầy toàn bộ chữ đen và bóng râm bên trong từng vùng biên ngoài lớn
        cnts0, _ = cv2.findContours(raw_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        filled = np.zeros((sh, sw), dtype=np.uint8)
        min_blob_area = sh * sw * 0.05
        for c in cnts0:
            if cv2.contourArea(c) > min_blob_area:
                cv2.drawContours(filled, [c], -1, 255, cv2.FILLED)

        # Cắt đứt các dải lóa sáng mặt bàn nối trang giấy với quyển vở/vật thể bên cạnh
        k_open_sz = max(25, (min(sh, sw) // 16) | 1)
        opened = cv2.morphologyEx(
            filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_open_sz, k_open_sz))
        )

        nl, lbls, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
        if nl <= 1:
            return False, cv_img

        cx_mid, cy_mid = sw // 2, sh // 2
        best_lbl = -1
        best_score = -1.0
        for lbl in range(1, nl):
            area = float(stats[lbl, cv2.CC_STAT_AREA])
            if area < sh * sw * 0.20:
                continue
            x0, y0 = stats[lbl, cv2.CC_STAT_LEFT], stats[lbl, cv2.CC_STAT_TOP]
            cw, ch = stats[lbl, cv2.CC_STAT_WIDTH], stats[lbl, cv2.CC_STAT_HEIGHT]
            has_center = (x0 <= cx_mid <= x0 + cw) and (y0 <= cy_mid <= y0 + ch)
            score = area * (3.0 if has_center else 0.15)
            if score > best_score:
                best_score = score
                best_lbl = lbl

        if best_lbl < 0:
            return False, cv_img

        solid = (lbls == best_lbl).astype(np.uint8) * 255

        # Cắt tỉa các phần lồi hẹp ở rìa (ví dụ góc quyển vở dính qua vệt lóa < 46% bề rộng/cao trang chính)
        col_h = np.sum(solid > 0, axis=0)
        row_w = np.sum(solid > 0, axis=1)
        pos_cols = col_h[col_h > 0]
        pos_rows = row_w[row_w > 0]
        if len(pos_cols) > 0 and len(pos_rows) > 0:
            med_h = float(np.percentile(pos_cols, 65))
            med_w = float(np.percentile(pos_rows, 65))
            solid[:, col_h < med_h * 0.46] = 0
            solid[row_w < med_w * 0.46, :] = 0
            solid = cv2.morphologyEx(
                solid, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))
            )
            nl2, lbls2, stats2, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
            if nl2 > 1:
                best2 = max(range(1, nl2), key=lambda i: stats2[i, cv2.CC_STAT_AREA])
                solid = (lbls2 == best2).astype(np.uint8) * 255

        # Nới nhẹ biên an toàn để giữ trọn vẹn các ký tự sát mép giấy quăn
        solid = cv2.dilate(solid, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)), iterations=1)

        if scale < 1.0:
            full_mask = cv2.resize(solid, (w, h), interpolation=cv2.INTER_LINEAR)
            full_mask = (full_mask >= 127).astype(np.uint8) * 255
        else:
            full_mask = solid

        ys, xs = np.where(full_mask > 0)
        if len(xs) < 500:
            return False, cv_img

        # Xóa sạch toàn bộ nền mặt bàn, sách vở, hộp bút bên ngoài tờ giấy thành trắng tinh
        cleaned_full = cv_img.copy()
        if len(cleaned_full.shape) == 3:
            cleaned_full[full_mask == 0] = (255, 255, 255)
        else:
            cleaned_full[full_mask == 0] = 255

        pad = max(8, int(min(h, w) * 0.01))
        x_min = max(0, int(np.min(xs)) - pad)
        y_min = max(0, int(np.min(ys)) - pad)
        x_max = min(w, int(np.max(xs)) + pad)
        y_max = min(h, int(np.max(ys)) + pad)

        cropped = cleaned_full[y_min:y_max, x_min:x_max]
        if cropped.shape[0] < 200 or cropped.shape[1] < 200:
            return False, cv_img

        return True, cropped

    @classmethod
    def dewarp_pil_photo(cls, pil_img: Image.Image) -> Image.Image:
        cv_img = cls.pil_to_cv2(pil_img)
        was_dewarped, result_cv = cls.detect_and_dewarp_page(cv_img)
        if was_dewarped:
            result_cv = cls.trim_scanner_borders(result_cv)
        return cls.cv2_to_pil(result_cv)
