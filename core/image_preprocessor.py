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
        Khử con dấu đỏ trường học ("ĐỀ CHÍNH THỨC") đè lên chữ toán học, nhưng CẨN TRỌNG
        giữ lại các đường đồ thị/hình vẽ màu xanh dương hoặc xanh lá!
        Chỉ lọc dải màu ĐỎ / HỒNG ĐỎ của mực dấu (Hue 0..14 hoặc 165..180 trong OpenCV HSV)
        có độ sáng trung bình-cao (V > 85) để không ăn lẹm vào nét chữ đen (V <= 85) nằm bên dưới dấu.
        """
        if len(cv_img.shape) != 3:
            return cv_img

        hsv = cv2.cvtColor(cv_img, cv2.COLOR_BGR2HSV)
        h_ch, s_ch, v_ch = cv2.split(hsv)

        # Chỉ bắt dải màu Đỏ / Cam-Đỏ / Hồng-Đỏ của con dấu mộc đỏ (tránh xóa nhầm đồ thị màu xanh!)
        is_red_hue = (h_ch <= 14) | (h_ch >= 165)
        is_saturated = s_ch >= 65
        is_not_black_ink = v_ch > 85

        red_stamp_mask = is_red_hue & is_saturated & is_not_black_ink
        if not np.any(red_stamp_mask):
            return cv_img

        out = cv_img.copy()
        # Thay vùng mực dấu đỏ bằng nền giấy sáng tự nhiên
        out[red_stamp_mask] = (252, 252, 252)
        return out

    @classmethod
    def whiten_background(cls, cv_img: np.ndarray) -> np.ndarray:
        """
        Removes shadows, paper yellowing, gutter/spine gradients and uneven illumination.
        Combines gentle CLAHE + Illumination Division + Soft LUT so faint pencil diagrams,
        thin fraction bars, and square-root radicals stay unbroken.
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
        k_size = max(25, (min(sh, sw) // 30) | 1)  # must be odd
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_size, k_size))

        # Morphological closing estimates background surface
        bg_small = cv2.morphologyEx(small_gray, cv2.MORPH_CLOSE, kernel)
        bg_small = cv2.GaussianBlur(bg_small, (k_size, k_size), 0)

        # Upscale background surface back to full resolution
        if scale < 1.0:
            bg = cv2.resize(bg_small, (w, h), interpolation=cv2.INTER_LINEAR)
        else:
            bg = bg_small

        # Illumination division: (gray / bg) * 255
        bg = np.maximum(bg, 1)
        diff = cv2.divide(gray, bg, scale=255.0)

        # Gentle CLAHE helps recover faint photocopy fractions & superscripts before background clipping
        clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
        diff = clahe.apply(diff)

        # Dynamic range stretch
        norm = cv2.normalize(diff, None, alpha=0, beta=255, norm_type=cv2.NORM_MINMAX)

        # Soft LUT curve: paper background (>=230) -> pure white 255, deep text (<=38) -> 0
        # Preserves mid-gray faint pencil / thin lines (40..229) cleanly
        lut = np.zeros(256, dtype=np.uint8)
        for i in range(256):
            if i >= 230:
                lut[i] = 255
            elif i <= 38:
                lut[i] = 0
            else:
                lut[i] = int(((i - 38) / (230 - 38)) * 255)

        enhanced_gray = cv2.LUT(norm, lut)

        # Subtle unsharp masking for crisp math & geometry
        blurred = cv2.GaussianBlur(enhanced_gray, (0, 0), 1.6)
        sharpened = cv2.addWeighted(enhanced_gray, 1.22, blurred, -0.22, 0)

        if is_color:
            # Lọc giảm độ bão hòa màu ở vùng nền giấy đã được tẩy trắng để không còn vệt ố vàng
            white_bg_mask = sharpened >= 248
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
    def detect_and_dewarp_page(cls, cv_img: np.ndarray) -> Tuple[bool, np.ndarray]:
        h, w = cv_img.shape[:2]
        target_h = 800
        scale = target_h / float(h)
        if scale < 1.0:
            small = cv2.resize(cv_img, (0, 0), fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        else:
            small = cv_img.copy()
            scale = 1.0

        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if len(small.shape) == 3 else small.copy()
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edged = cv2.Canny(blurred, 60, 180)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        closed = cv2.morphologyEx(edged, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

        total_area = small.shape[0] * small.shape[1]
        for c in contours:
            area = cv2.contourArea(c)
            if area < total_area * 0.35 or area > total_area * 0.98:
                continue

            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.025 * peri, True)

            if len(approx) == 4:
                pts = approx.reshape(4, 2) / scale
                warped = cls.four_point_transform(cv_img, pts)
                wh, ww = warped.shape[:2]
                if ww >= 200 and wh >= 200:
                    return True, warped

        return False, cv_img

    @classmethod
    def dewarp_pil_photo(cls, pil_img: Image.Image) -> Image.Image:
        cv_img = cls.pil_to_cv2(pil_img)
        was_dewarped, result_cv = cls.detect_and_dewarp_page(cv_img)
        if was_dewarped:
            result_cv = cls.trim_scanner_borders(result_cv)
            result_cv = cls.whiten_background(result_cv)
        return cls.cv2_to_pil(result_cv)
