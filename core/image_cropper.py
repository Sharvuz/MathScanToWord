import os
import cv2
import numpy as np
from PIL import Image
from typing import List, Dict, Any, Tuple, Optional, Union

class ImageCropper:
    """
    Bộ cắt ảnh thông minh tích hợp thị giác máy tính & OpenCV:
    1. Hút viền nét vẽ tự động (Smart Contour Auto-Snap):
       - Mở rộng vùng quét an toàn (Search Margin) để khôi phục các đỉnh (A, B, C) bị cắt hụt.
       - Tách và loại bỏ các dòng chữ đề bài hoặc tiêu đề trang bị cắt dính (Text Line Stripping).
       - Phân tích thành phần liên thông (Connected Components) để hút nam châm ôm sát viền nét vẽ và nhãn đỉnh.
       - Bổ sung khoảng thở cân đối (Safe Padding).
    2. Bộ lọc hình rỗng (Blank / Noise Rejector):
       - Nhận diện và loại bỏ các khung cắt chỉ có giấy trắng, hạt bụi, hoặc đường kẻ phân cách vô nghĩa.
    """

    @classmethod
    def is_blank_or_noise(cls, img_or_path: Union[str, Image.Image, np.ndarray]) -> Tuple[bool, str]:
        """
        Kiểm tra ảnh cắt có phải là hình rỗng, nhiễu scan, hay đường kẻ rác hay không:
        - Kích thước < 30px -> Rỗng/nhiễu.
        - Tỉ lệ quá dẹt (> 14:1) và bề ngang/dọc nhỏ -> Đường kẻ mép trang.
        - Số pixel mực đen < 60 hoặc tỉ lệ mực < 0.12% -> Khung trắng không có hình.
        - Mực đen > 88% -> Vết đen bóng gáy scan.
        - Số pixel cạnh Canny < 45 -> Không có nét vẽ hình học/đồ thị.
        Trả về (is_blank: bool, reason: str).
        """
        if isinstance(img_or_path, str):
            if not os.path.exists(img_or_path):
                return True, "File ảnh không tồn tại"
            try:
                with Image.open(img_or_path) as pil_im:
                    cv_img = cv2.cvtColor(np.array(pil_im.convert("RGB")), cv2.COLOR_RGB2BGR)
            except Exception as e:
                return True, f"Lỗi đọc ảnh: {e}"
        elif isinstance(img_or_path, Image.Image):
            cv_img = cv2.cvtColor(np.array(img_or_path.convert("RGB")), cv2.COLOR_RGB2BGR)
        elif isinstance(img_or_path, np.ndarray):
            cv_img = img_or_path
        else:
            return True, "Định dạng ảnh không hợp lệ"

        h, w = cv_img.shape[:2]
        if w < 30 or h < 30:
            return True, f"Kích thước quá nhỏ ({w}x{h} px < 30px)"

        aspect = max(w / max(h, 1), h / max(w, 1))
        if aspect > 7.0 and min(w, h) < 60:
            return True, f"Đường kẻ đơn / vết nhiễu mép trang (tỉ lệ {aspect:.1f}:1)"

        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY) if len(cv_img.shape) == 3 else cv_img

        dark_mask = (gray < 200).astype(np.uint8)
        dark_pixels = int(np.sum(dark_mask))
        total_pixels = w * h
        ink_ratio = dark_pixels / max(total_pixels, 1)

        if dark_pixels < 60:
            return True, f"Hình rỗng (chỉ có {dark_pixels} pixel mực < 60)"

        if ink_ratio < 0.0012:
            return True, f"Mật độ nét quá thưa ({ink_ratio * 100:.2f}% < 0.12%)"

        if ink_ratio > 0.88:
            return True, f"Khung đen đặc / bóng gáy scan ({ink_ratio * 100:.1f}% mực)"

        edges = cv2.Canny(gray, 40, 140)
        edge_pixels = int(np.sum(edges > 0))

        if edge_pixels < 45:
            return True, f"Không có nét vẽ / cấu trúc hình học (chỉ có {edge_pixels} pixel cạnh)"

        return False, "Hình hợp lệ"

    @classmethod
    def is_photo_or_rich_illustration(cls, cv_img: np.ndarray) -> bool:
        """
        Nhận diện ảnh cắt có phải là ảnh chụp thực tế hoặc tranh minh họa tô màu phong phú hay không
        (ví dụ: ảnh chụp giếng trời, kim tự tháp Louvre, mái nhà, phong cảnh...).
        """
        if cv_img is None or cv_img.size == 0:
            return False
        gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY) if len(cv_img.shape) == 3 else cv_img
        bright_bg_ratio = float(np.mean(gray >= 215))
        # Ảnh chụp thực tế thường có nền trời/cây/vật thể phủ kín (tỉ lệ nền trắng < 48%)
        if bright_bg_ratio < 0.48:
            return True

        if len(cv_img.shape) == 3:
            hsv = cv2.cvtColor(cv_img, cv2.COLOR_BGR2HSV)
            h_ch, s_ch, v_ch = cv2.split(hsv)
            colorful_mid = (s_ch >= 42) & (v_ch >= 35) & (v_ch <= 232)
            colorful_ratio = float(np.mean(colorful_mid))
            if colorful_ratio >= 0.22:
                # Đếm số dải màu Hue khác nhau để phân biệt tranh/ảnh màu với hình học 1 màu tô đơn sắc
                hues = h_ch[colorful_mid]
                hist, _ = np.histogram(hues, bins=12, range=(0, 180))
                active_bins = int(np.sum(hist > max(20, int(len(hues) * 0.04))))
                if active_bins >= 3:
                    return True
        return False

    @classmethod
    def polish_cropped_figure(cls, crop_path: str) -> str:
        """
        Làm sạch nền giấy xám/ố vàng và vệt bóng mờ trên hình cắt từ ảnh chụp điện thoại / trang scan
        để khi chèn vào trang Word trắng tinh không lộ khung nền xám, NHƯNG bảo toàn 100% ảnh chụp màu
        thực tế và các vùng tô xám có chủ đích bên trong hình học/sơ đồ (lối đi, ao cá, mặt phẳng 3D).
        """
        if not crop_path or not os.path.exists(crop_path):
            return crop_path
        try:
            with Image.open(crop_path) as pil_im:
                cv_img = cv2.cvtColor(np.array(pil_im.convert("RGB")), cv2.COLOR_RGB2BGR)

            h, w = cv_img.shape[:2]
            if h < 25 or w < 25:
                return crop_path

            # Không can thiệp vào ảnh chụp đời thực / tranh màu
            if cls.is_photo_or_rich_illustration(cv_img):
                return crop_path

            gray = cv2.cvtColor(cv_img, cv2.COLOR_BGR2GRAY)
            # Nếu nền vốn đã trắng tinh sạch sẽ (>= 78% pixel >= 248) -> giữ nguyên tuyệt đối độ sắc nét gốc
            if float(np.mean(gray >= 248)) >= 0.78 and float(np.mean((gray >= 205) & (gray < 245))) < 0.04:
                return crop_path

            # Làm phẳng nền giấy cục bộ cho hình cắt từ ảnh chụp / giấy xám
            lab = cv2.cvtColor(cv_img, cv2.COLOR_BGR2LAB)
            l_ch, a_ch, b_ch = cv2.split(lab)

            k_sz = max(21, (min(h, w) // 6) | 1)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_sz, k_sz))
            bg = cv2.morphologyEx(l_ch, cv2.MORPH_CLOSE, kernel)
            bg = cv2.GaussianBlur(bg, (k_sz, k_sz), 0)
            # Bảo vệ các ô tô xám lớn (lối đi, mảnh đất xây nhà) không bị nhầm là bóng nền:
            # Nền giấy thực sự có độ sáng tối thiểu bằng phân vị 78% của toàn ảnh crop
            paper_floor = int(max(175, np.percentile(l_ch, 78) - 18))
            bg = np.maximum(bg, paper_floor)

            norm_l = cv2.divide(l_ch, np.maximum(bg, 1), scale=255.0)
            # Nếu toàn bộ nét vẽ của hình in quá mờ (min > 65, vd hình photocopy nhạt mực), tăng điểm đen lên 78 để nét rõ đậm
            p2_dark = float(np.percentile(norm_l, 2))
            black_pt = 78 if p2_dark > 75 else 48
            lut = np.zeros(256, dtype=np.uint8)
            for i in range(256):
                if i >= 232:
                    lut[i] = 255
                elif i <= black_pt:
                    lut[i] = 0
                else:
                    t = (i - black_pt) / float(232 - black_pt)
                    lut[i] = int(np.clip(np.power(t, 1.12) * 255.0, 0, 255))

            clean_l = cv2.LUT(norm_l, lut)
            white_mask = clean_l >= 245
            a_clean = a_ch.copy()
            b_clean = b_ch.copy()
            a_clean[white_mask] = 128
            b_clean[white_mask] = 128

            out_bgr = cv2.cvtColor(cv2.merge([clean_l, a_clean, b_clean]), cv2.COLOR_LAB2BGR)
            Image.fromarray(cv2.cvtColor(out_bgr, cv2.COLOR_BGR2RGB)).save(crop_path, "PNG", optimize=True)
        except Exception:
            pass
        return crop_path

    @classmethod
    def refine_pixel_box(
        cls,
        page_image: Image.Image,
        pixel_box: Tuple[int, int, int, int]
    ) -> Tuple[int, int, int, int]:
        """
        Thuật toán Hút viền nét vẽ tự động an toàn (Anchored Smart Contour Auto-Snap):
        1. Loại bỏ các dòng chữ đề bài thừa ở mép trên/dưới VÀ mảnh chữ lẻ từ cột văn bản bên trái/phải
           bị lọt vào rìa khung cắt (như 'và', 'như', 'u,').
        2. Cố định neo nội dung cốt lõi (Core Anchor): KHÔNG BAO GIỜ cho phép cắt hụt làm chiều cao/rộng
           sụt xuống dưới 55% khung nhận diện ban đầu (chống lỗi cắt mất hình tứ giác nghiêng).
        3. Mở rộng vùng quét an toàn 4.5% nhưng CHỈ thu nạp các nhãn đỉnh (A, B, C, S, số đo...) nằm sát
           (<= 16px) khối hình học chính, tuyệt đối không kéo dính dòng chữ đề bài xung quanh.
        """
        width, height = page_image.size
        left, top, right, bottom = pixel_box
        bw = right - left
        bh = bottom - top
        if bw < 30 or bh < 30:
            return pixel_box

        # Nếu là ảnh chụp màu phủ kín khung -> chỉ cắt đúng tọa độ không tách nét chữ đen
        init_crop_rgb = np.array(page_image.crop((left, top, right, bottom)).convert("RGB"))
        if cls.is_photo_or_rich_illustration(cv2.cvtColor(init_crop_rgb, cv2.COLOR_RGB2BGR)):
            return pixel_box

        # 1. Vùng tìm kiếm mở rộng để cứu các đỉnh/nhãn A, B, C, S nằm sát rìa khung AI
        search_x = max(22, min(54, int(bw * 0.048)))
        search_y = max(20, min(48, int(bh * 0.048)))

        exp_l = max(0, left - search_x)
        exp_t = max(0, top - search_y)
        exp_r = min(width, right + search_x)
        exp_b = min(height, bottom + search_y)

        roi_crop = page_image.crop((exp_l, exp_t, exp_r, exp_b))
        rw, rh = roi_crop.size
        if rw < 30 or rh < 30:
            return pixel_box

        arr = np.array(roi_crop.convert("L"))
        # Ngưỡng thích ứng theo độ sáng nền cục bộ của vùng crop (an toàn cho cả PDF trắng tinh và ảnh chụp hơi xám)
        paper_p80 = float(np.percentile(arr, 80))
        ink_thresh = int(min(205, max(145, paper_p80 - 34)))
        dark = (arr < ink_thresh).astype(np.uint8)

        # Tọa độ tương đối của khung gốc AI bên trong roi_crop
        orig_l = left - exp_l
        orig_t = top - exp_t
        orig_r = right - exp_l
        orig_b = bottom - exp_t

        inner_dark = dark[orig_t:orig_b, orig_l:orig_r]
        ih, iw = inner_dark.shape[:2]
        if ih < 20 or iw < 20 or int(np.sum(inner_dark)) < 25:
            return pixel_box

        # 2A. Tách dòng chữ đề bài bị cắt dính ở mép trên/dưới bên trong khung gốc (có khóa bảo vệ >= 55% bh)
        row_sums = np.sum(inner_dark, axis=1)
        row_min_px = max(4, int(iw * 0.004))
        blocks = []
        in_b = False
        st = 0
        for y, cnt in enumerate(row_sums):
            if cnt >= row_min_px:
                if not in_b:
                    st = y
                    in_b = True
            elif in_b:
                blocks.append((st, y - 1, y - st))
                in_b = False
        if in_b:
            blocks.append((st, ih - 1, ih - st))

        core_t = 0
        core_b = ih
        if len(blocks) >= 2:
            # Khối chính là khối có tổng lượng mực hoặc chiều cao lớn nhất
            main_idx = max(range(len(blocks)), key=lambda i: (blocks[i][2], int(np.sum(row_sums[blocks[i][0]:blocks[i][1]+1]))))
            main_h = blocks[main_idx][2]
            min_gap = max(7, int(ih * 0.015))

            cand_t = 0
            for i in range(main_idx):
                b_st, b_en, b_h = blocks[i]
                gap = blocks[i + 1][0] - b_en
                if gap >= min_gap and b_h < int(ih * 0.20) and b_h < int(main_h * 0.35):
                    cand_t = blocks[i + 1][0]

            cand_b = ih
            for i in range(len(blocks) - 1, main_idx, -1):
                b_st, b_en, b_h = blocks[i]
                gap = b_st - blocks[i - 1][1]
                if gap >= min_gap and b_h < int(ih * 0.20) and b_h < int(main_h * 0.35):
                    cand_b = blocks[i - 1][1] + 1

            # Khóa an toàn: chỉ chấp nhận cắt dòng chữ nếu phần hình còn lại vẫn >= 55% chiều cao khung gốc
            if (cand_b - cand_t) >= int(ih * 0.55):
                core_t, core_b = cand_t, cand_b

        # 2B. Tách mảnh chữ thừa từ cột văn bản bên trái/phải dính sát rìa khung (như 'và', 'như', 'u,')
        sub_dark = inner_dark[core_t:core_b, :]
        col_sums = np.sum(sub_dark, axis=0)
        col_blocks = []
        in_cb = False
        cst = 0
        for x, cnt in enumerate(col_sums):
            if cnt >= 2:
                if not in_cb:
                    cst = x
                    in_cb = True
            elif in_cb:
                col_blocks.append((cst, x - 1, x - cst))
                in_cb = False
        if in_cb:
            col_blocks.append((cst, iw - 1, iw - cst))

        core_l = 0
        core_r = iw
        if len(col_blocks) >= 2:
            # Nếu khối ngoài cùng sát mép trái rất hẹp (< 13% iw, chạm sát mép <= 4px) và cách phần hình chính >= 11px
            first_st, first_en, first_w = col_blocks[0]
            if first_st <= 4 and first_w < int(iw * 0.13) and (col_blocks[1][0] - first_en) >= 11:
                if (core_r - col_blocks[1][0]) >= int(iw * 0.60):
                    core_l = col_blocks[1][0]

            last_st, last_en, last_w = col_blocks[-1]
            if last_en >= iw - 5 and last_w < int(iw * 0.13) and (last_st - col_blocks[-2][1]) >= 11:
                if (col_blocks[-2][1] + 1 - core_l) >= int(iw * 0.60):
                    core_r = col_blocks[-2][1] + 1

        # 3. Xây dựng mặt nạ neo cốt lõi (Core Figure Mask) trong hệ tọa độ roi_crop
        abs_core_t = orig_t + core_t
        abs_core_b = orig_t + core_b
        abs_core_l = orig_l + core_l
        abs_core_r = orig_l + core_r

        core_seed = np.zeros_like(dark)
        core_seed[abs_core_t:abs_core_b, abs_core_l:abs_core_r] = dark[abs_core_t:abs_core_b, abs_core_l:abs_core_r]
        if int(np.sum(core_seed)) < 20:
            return pixel_box

        # Nới vùng bắt nhãn đỉnh / mũi tên quanh nét hình chính tối đa 16px (không bắt dòng chữ rời ở xa!)
        reach_px = max(12, min(20, int(min(bw, bh) * 0.06)))
        reach_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach_px * 2 + 1, reach_px * 2 + 1))
        anchor_zone = cv2.dilate(core_seed * 255, reach_kernel, iterations=1) > 0

        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
        diagram_boxes = []
        for i in range(1, num_labels):
            cx = stats[i, cv2.CC_STAT_LEFT]
            cy = stats[i, cv2.CC_STAT_TOP]
            cw = stats[i, cv2.CC_STAT_WIDTH]
            ch = stats[i, cv2.CC_STAT_HEIGHT]
            c_area = stats[i, cv2.CC_STAT_AREA]
            if c_area < 4:
                continue

            # Bỏ qua thành phần kéo ngang quá rộng nằm hoàn toàn ngoài core_t..core_b (dòng câu hỏi trên/dưới)
            if (cy + ch <= abs_core_t or cy >= abs_core_b) and cw > int(bw * 0.45):
                continue

            comp_slice = (labels[cy:cy+ch, cx:cx+cw] == i)
            zone_slice = anchor_zone[cy:cy+ch, cx:cx+cw]
            if np.any(comp_slice & zone_slice):
                diagram_boxes.append((cx, cy, cx + cw, cy + ch))

        if not diagram_boxes:
            return pixel_box

        snap_l = min(b[0] for b in diagram_boxes)
        snap_t = min(b[1] for b in diagram_boxes)
        snap_r = max(b[2] for b in diagram_boxes)
        snap_b = max(b[3] for b in diagram_boxes)

        # Khóa bảo toàn kích thước cuối cùng: nếu sau khi hút viền bị hụt > 48% chiều rộng/cao, giữ nguyên khung an toàn
        if (snap_r - snap_l) < int(bw * 0.48) or (snap_b - snap_t) < int(bh * 0.48):
            return pixel_box

        pad = max(10, int(min(bw, bh) * 0.02))
        final_l = max(0, exp_l + snap_l - pad)
        final_t = max(0, exp_t + snap_t - pad)
        final_r = min(width, exp_l + snap_r + pad)
        final_b = min(height, exp_t + snap_b + pad)

        return (int(final_l), int(final_t), int(final_r), int(final_b))

    @classmethod
    def crop_figure(
        cls,
        page_image: Image.Image,
        box_2d: List[float],
        output_path: str,
        padding: int = 5,
        auto_refine: bool = True,
        polish: bool = True
    ) -> Tuple[str, List[float]]:
        """
        Cắt hình vẽ từ page_image với tọa độ chuẩn hóa box_2d [ymin, xmin, ymax, xmax].
        Tự động tinh chỉnh viền (auto_refine=True) để loại bỏ chữ thừa và ôm sát nét vẽ.
        Trả về (đường_dẫn_ảnh_đã_cắt, tọa_độ_box_2d_đã_tinh_chỉnh).
        """
        width, height = page_image.size
        ymin, xmin, ymax, xmax = box_2d

        # Phát hiện tỉ lệ (0..1000 hay 0..1)
        scale_y = height / 1000.0 if max(ymin, xmin, ymax, xmax) > 1.0 else height
        scale_x = width / 1000.0 if max(ymin, xmin, ymax, xmax) > 1.0 else width

        top = max(0, int(ymin * scale_y))
        left = max(0, int(xmin * scale_x))
        bottom = min(height, int(ymax * scale_y))
        right = min(width, int(xmax * scale_x))

        if right <= left or bottom <= top:
            top, left, bottom, right = 0, 0, min(100, height), min(100, width)

        # Áp dụng bộ lọc thị giác máy tính tinh chỉnh viền
        if auto_refine:
            left, top, right, bottom = cls.refine_pixel_box(page_image, (left, top, right, bottom))

        cropped = page_image.crop((left, top, right, bottom))
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        cropped.save(output_path, "PNG", quality=95)
        if polish:
            cls.polish_cropped_figure(output_path)

        # Tính toán lại box_2d chuẩn hóa 0..1000 sau khi tinh chỉnh
        refined_box_2d = [
            (top / height) * 1000.0,
            (left / width) * 1000.0,
            (bottom / height) * 1000.0,
            (right / width) * 1000.0
        ]

        return output_path, refined_box_2d

    @classmethod
    def crop_pixel_box(
        cls,
        page_image: Image.Image,
        pixel_box: Tuple[int, int, int, int],
        output_path: str
    ) -> str:
        """
        Cắt trực tiếp theo pixel (left, top, right, bottom).
        Dùng khi người dùng kéo thả khung trong bộ chỉnh sửa.
        """
        left, top, right, bottom = pixel_box
        width, height = page_image.size
        left = max(0, min(width - 1, int(left)))
        top = max(0, min(height - 1, int(top)))
        right = max(left + 1, min(width, int(right)))
        bottom = max(top + 1, min(height, int(bottom)))

        cropped = page_image.crop((left, top, right, bottom))
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        cropped.save(output_path, "PNG", quality=95)
        if polish:
            cls.polish_cropped_figure(output_path)
        return output_path

    @staticmethod
    def rotate_cropped_file(crop_path: str, angle: int = 90) -> bool:
        """
        Xoay file ảnh đã cắt trên đĩa theo góc (90 độ theo chiều kim đồng hồ, -90, 180).
        Cập nhật trực tiếp file PNG để Word và LaTeX tự động nhận ảnh chuẩn.
        """
        if not os.path.exists(crop_path):
            return False
        try:
            with Image.open(crop_path) as im:
                if angle == 90 or angle == -270:
                    rotated = im.transpose(Image.Transpose.ROTATE_270)  # 90 deg Clockwise
                elif angle == -90 or angle == 270:
                    rotated = im.transpose(Image.Transpose.ROTATE_90)   # 90 deg Counter-Clockwise
                elif angle == 180 or angle == -180:
                    rotated = im.transpose(Image.Transpose.ROTATE_180)  # 180 deg
                else:
                    rotated = im.rotate(-angle, expand=True)
                rotated.save(crop_path, "PNG", quality=95)
            return True
        except Exception:
            return False

