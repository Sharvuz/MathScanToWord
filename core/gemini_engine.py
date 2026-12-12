import time
import json
import base64
import requests
import io
import re
import threading
import logging
from typing import List, Dict, Any, Optional, Callable, Tuple
from PIL import Image

from core.app_paths import is_valid_api_key_format

logger = logging.getLogger("GeminiEngine")

SYSTEM_PROMPT = """Bạn là chuyên gia số hóa tài liệu toán học Việt Nam với độ chính xác tuyệt đối.
Nhiệm vụ của bạn là đọc hình ảnh trang sách toán scan này và trích xuất thành văn bản có công thức toán học chuẩn LaTeX (hỗ trợ MathType Toggle TeX) và nhận diện tọa độ các hình minh họa/hình học/đồ thị.

QUY TẮC CỐT LÕI:
1. ĐỊNH DẠNG VĂN BẢN VÀ CÔNG THỨC TOÁN CHO MATHTYPE:
- VĂN BẢN TIẾNG VIỆT THƯỜNG (Lời dẫn đề bài, câu hỏi, hướng dẫn giải, chọn đáp án):
  Viết tiếng Việt bình thường. TUYỆT ĐỐI KHÔNG bọc các từ tiếng Việt thông thường vào trong \\text{...} (ví dụ: TUYỆT ĐỐI KHÔNG viết \\text{Câu}, \\text{Tam giác}, \\text{Chọn}, \\text{Áp dụng}, \\text{Giá trị}).
  TUYỆT ĐỐI KHÔNG bọc cả câu văn vào trong dấu $...$.
- CÔNG THỨC TOÁN HỌC: MỌI biểu thức, phương trình, số đo, phân số, đáp án trắc nghiệm BẮT BUỘC nằm trong $...$ (nội dòng) hoặc $$...$$ (khối riêng).
  Ví dụ: Viết A. $\\dfrac{\\sqrt{55}}{2}$, TUYỆT ĐỐI KHÔNG viết cộc lốc A. \\frac{\\sqrt{55}}{2}.
  \\text{...} CHỈ ĐƯỢC PHÉP DÙNG khi nằm bên trong $...$ cho đơn vị đo hoặc chú thích (ví dụ: $S_{\\text{tam giác}}$, $V = 10\\text{ cm}^3$, $\\text{tuổi của Bình}$, $2{,}5\\text{ mét}$).
- KÝ HIỆU HÌNH HỌC & ĐIỂM: Các đỉnh, cạnh, tam giác (A, B, C, K, M, N, AB, BC, AH, \\Delta ABC) là biến toán học, VIẾT TRỰC TIẾP LÀ $A$, $B$, $K$, $BC$, $\\Delta ABC$.
- KÝ TỰ Ô VUÔNG RỖNG: Nếu trang scan có ô vuông rỗng do lỗi font scan (như [□; 2] hoặc M(□; ...)), hãy khôi phục đúng ký tự toán học (như dấu trừ $[-1; 2]$) hoặc loại bỏ ô vuông vô nghĩa.
- BÀI TOÁN THỰC TẾ & LỜI VĂN DÀI: Với các bài toán có nhiều câu văn hoặc dữ kiện số đo, hãy trình bày cấu trúc mạch lạc, mỗi câu văn hoặc số liệu đo lường viết trên một dòng riêng biệt, công thức và số đo bọc trong $...$. Điều này giúp tài liệu sư phạm sáng sủa và không bị dính khối văn bản.
- Dùng \\dfrac{...}{...} cho phân số, \\begin{cases} ... \\end{cases} cho hệ phương trình.
- Góc dùng \\widehat{ABC}, vectơ dùng \\vec{a} hoặc \\overrightarrow{AB}.

2. BẢNG BIỂU (BẢNG ĐÁP ÁN, HƯỚNG DẪN CHẤM, TIÊU ĐỀ ĐỀ THI):
- Định dạng chuẩn bảng Markdown: | Cột 1 | Cột 2 | Cột 3 | kèm dòng gạch ngang |---|---|---|.
- Xuống dòng bên trong ô của bảng: dùng thẻ <br>.
- Với Bảng Hướng dẫn chấm / Thang điểm: BẮT BUỘC dùng cấu trúc 3 cột: `| Câu | Đáp án | Điểm |`. Nếu lời giải có hình vẽ minh họa, hãy đặt thẻ `[HINH_X]` ngay bên trong ô của cột `Đáp án`.
- Với Tiêu đề đầu đề thi (có Logo hoặc Tên trường/Trung tâm bên trái và Tiêu đề bài thi bên phải): định dạng thành bảng 1 dòng 2 cột Markdown: `| TRUNG TÂM BDVH ÁNH SAO | BÀI THI GIỮA HỌC KÌ 1 – Môn Toán 9 <br> Thời gian: 120 phút |`.

3. NHẬN DIỆN VÀ TỌA ĐỘ HÌNH VẼ / HÌNH HỌC / ĐỒ THỊ:
- KHÔNG vẽ lại hình bằng ASCII hay TikZ.
- Xác định tọa độ Bounding Box box_2d theo thang đo 0 đến 1000: [ymin, xmin, ymax, xmax].
- ĐẶC BIỆT VỚI HÌNH HỌC: Trong trường "description" của mỗi hình, hãy mô tả chi tiết đầy đủ các yếu tố hình học (ví dụ: 'Tam giác ABC vuông tại A, đường cao AH, HD vuông góc AB tại D, HE vuông góc AC tại E') để hệ thống AI Artist tự động vẽ lại hình 2D trực diện siêu nét.
- NGUYÊN TẮC CẮT HÌNH CHÍNH XÁC:
  + Tọa độ BẮT BUỘC CHỈ ÔM SÁT HÌNH VẼ / ĐỒ THỊ / HÌNH HỌC VÀ CÁC ĐIỂM ĐỈNH (A, B, C...).
  + TUYỆT ĐỐI KHÔNG CHỨA DÒNG TIÊU ĐỀ TRANG (như tên trường, số trang, tiêu đề 'Bộ đề ôn...', đường kẻ phân cách ở mép trên).
  + TUYỆT ĐỐI KHÔNG CẮT DÍNH DÒNG CHỮ ĐỀ BÀI Ở TRÊN HOẶC DƯỚI HÌNH (như 'Đoạn thẳng PQ', 'Cho tam giác...', 'chứa 5 viên bi...').
  + Đặt đúng thẻ [HINH_1], [HINH_2],... vào ngay bên dưới câu hỏi/bài toán có hình đó (hoặc trong ô bảng đáp án).

4. TƯƠNG THÍCH TRỘN ĐỀ THI, LỌC WATERMARK & SỬA LỖI FONT CŨ:
- BỎ QUA WATERMARK & TÊN MIỀN QUẢNG CÁO: Tuyệt đối KHÔNG chép lại các chữ đóng dấu chìm/watermark in chéo đè lên trang giấy (như tên trường in mờ chéo ngang trang, logo chìm) và KHÔNG chép tên miền website quảng cáo ở góc trang (như VIETMATHS.NET, TOANMATH.COM, THUVIENHOCLIEU.COM...).
- BỎ QUA SỐ TRANG LẺ Ở CUỐI TRANG & THẺ HTML LẠ: Không ghi số trang rời rạc ở chân trang (như 'Trang 1', 'TRANG 6', '26'). TUYỆT ĐỐI KHÔNG dùng các thẻ HTML như <p align="right">, <div>, <span> (chỉ dùng Markdown chuẩn và thẻ <br> bên trong bảng).
- TỰ ĐỘNG SỬA LỖI FONT TIẾNG VIỆT CŨ (VNI / TCVN3): Nếu tài liệu gốc bị lỗi bảng mã font cũ (ví dụ 'hỡnh thang cõn', 'định lớ', 'tớnh chất', 'tam giỏc vuụng', 'đường trũn'), hãy tự động khôi phục chuẩn chính tả tiếng Việt ('hình thang cân', 'định lý', 'tính chất', 'tam giác vuông', 'đường tròn').
- Các phương án trắc nghiệm viết chuẩn dạng A., B., C., D.
- ĐÁP ÁN ĐÚNG vs VẾT BÚT HỌC SINH LÀM NHÁP: CHỈ dùng thẻ <u>A.</u> hoặc <u>B.</u> khi đề gốc IN SẴN gạch chân/in màu đáp án chuẩn hoặc chỉ có duy nhất 1 đáp án đúng rõ ràng. Nếu là tờ đề chụp lại có vết bút bi học sinh khoanh nháp nhiều đáp án hoặc gạch xóa đè lên chữ cái A, B, C, D thì BỎ QUA vết bút nháp đó, viết A., B., C., D. sạch sẽ bình thường.
- Nếu đề có ghi sẵn mức độ [NB], [TH], [VD], [VDC], hãy giữ nguyên vẹn tag đó ở đầu mỗi câu hỏi.

5. ĐỊNH DẠNG ĐẦU RA (OUTPUT FORMAT):
Chỉ trả về DUY NHẤT một chuỗi JSON hợp lệ với cấu trúc sau:
{
  "figures": [
    {
      "id": "HINH_1",
      "box_2d": [ymin, xmin, ymax, xmax],
      "description": "Mô tả ngắn gọn về hình vẽ"
    }
  ],
  "markdown": "Toàn bộ nội dung văn bản và công thức toán học của trang, chứa các thẻ [HINH_1] đúng vị trí..."
}"""

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "figures": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "box_2d": {
                        "type": "ARRAY",
                        "items": {"type": "NUMBER"}
                    },
                    "description": {"type": "STRING"}
                },
                "required": ["id", "box_2d", "description"]
            }
        },
        "markdown": {"type": "STRING"}
    },
    "required": ["figures", "markdown"]
}


MODEL_FALLBACK_CHAIN = [
    "gemini-4-hydrogen",
    "gemini-3-flash-preview",
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
]


def _extract_non_thought_text(parts: List[Dict[str, Any]]) -> str:
    """Trích xuất văn bản trả lời chính thức từ phản hồi của Thinking Model (bỏ qua phần thought nháp)."""
    if not parts:
        return ""
    answer_chunks = [p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought") and p.get("text")]
    if answer_chunks:
        return "".join(answer_chunks)
    return "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text"))


class GeminiEngine:
    def __init__(
        self,
        api_keys: List[str],
        model: str = "gemini-3-flash-preview",
        slow_threshold_seconds: float = 35.0,
        log_callback: Optional[Callable[[str, str], None]] = None
    ):
        self.api_keys = [k.strip() for k in api_keys if is_valid_api_key_format(k)]
        self.model = model
        self.slow_threshold = slow_threshold_seconds
        self.log_callback = log_callback or (lambda msg, level: None)
        self.current_key_idx = 0
        self._lock = threading.Lock()
        self._schema_supported = True

    @staticmethod
    def _next_fallback_model(current_model: str) -> Optional[str]:
        if current_model in MODEL_FALLBACK_CHAIN:
            idx = MODEL_FALLBACK_CHAIN.index(current_model)
            if idx + 1 < len(MODEL_FALLBACK_CHAIN):
                return MODEL_FALLBACK_CHAIN[idx + 1]
            return None
        return "gemini-3-flash-preview"

    @staticmethod
    def test_api_key(api_key: str, model: str = "gemini-4-hydrogen", timeout: float = 20.0) -> Tuple[bool, str]:
        """Kiểm tra nhanh một API key có hoạt động hợp lệ hay không."""
        key = (api_key or "").strip()
        if not is_valid_api_key_format(key):
            return False, "Sai định dạng Key"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"Content-Type": "application/json", "X-goog-api-key": key}
        payload = {
            "contents": [{"parts": [{"text": "OK"}]}],
            "generationConfig": {"maxOutputTokens": 64, "temperature": 0.0}
        }
        try:
            t0 = time.time()
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            ms = int((time.time() - t0) * 1000)
            if resp.status_code == 200:
                return True, f"Hợp lệ ({ms}ms)"
            if resp.status_code == 429:
                return True, f"Hợp lệ - Chạm hạn mức tạm thời 429 ({ms}ms)"
            if resp.status_code == 503:
                return True, f"Hợp lệ - Server model đang bận 503 ({ms}ms)"
            err_msg = resp.text[:100].replace("\n", " ")
            return False, f"HTTP {resp.status_code}: {err_msg}"
        except Exception as e:
            return False, f"Lỗi kết nối: {e}"

    def log(self, message: str, level: str = "info"):
        """level can be 'info' (green/white), 'warning' (orange), 'error' (red), 'debug' (blue)"""
        now_str = time.strftime("[%H:%M:%S]")
        formatted = f"{now_str} {message}"
        self.log_callback(formatted, level)

    def get_current_key(self) -> str:
        with self._lock:
            if not self.api_keys:
                raise ValueError("Không có API Key hợp lệ nào được cấu hình!")
            return self.api_keys[self.current_key_idx]

    def rotate_to_next_key(self, reason: str = ""):
        with self._lock:
            if len(self.api_keys) <= 1:
                return
            old_idx = self.current_key_idx
            self.current_key_idx = (self.current_key_idx + 1) % len(self.api_keys)
            new_idx = self.current_key_idx
        self.log(
            f"{reason} Chuyển từ API {old_idx + 1} sang API {new_idx + 1}.",
            "warning"
        )

    @staticmethod
    def _encode_image_for_vision(image: Image.Image, max_side: int = 2400) -> str:
        """
        Chuẩn hóa ảnh gửi tới Gemini Vision:
        - Giữ nguyên độ nét 300 DPI lên tới cạnh dài 2400px (dùng LANCZOS nếu trang quá khổ).
        - Nén JPEG quality=92, subsampling=0 (4:4:4) giữ viền chữ toán học siêu nét, tải lên nhanh.
        """
        img_rgb = image.convert("RGB")
        w, h = img_rgb.size
        if max(w, h) > max_side:
            scale = max_side / float(max(w, h))
            new_size = (max(1, int(w * scale)), max(1, int(h * scale)))
            img_rgb = img_rgb.resize(new_size, Image.Resampling.LANCZOS)

        buffered = io.BytesIO()
        img_rgb.save(buffered, format="JPEG", quality=92, subsampling=0, optimize=True)
        return base64.b64encode(buffered.getvalue()).decode("utf-8")

    def process_page_image(
        self,
        image: Image.Image,
        page_num: int,
        preferred_key_idx: Optional[int] = None,
        recursion_depth: int = 0
    ) -> Dict[str, Any]:
        """
        Sends page image to Gemini with auto-retry, multi-key rotation,
        structured JSON schema, and automatic halved-page fallback on RECITATION or MAX_TOKENS.
        """
        if not self.api_keys:
            raise ValueError("Danh sách API Key trống hoặc chưa có Key hợp lệ!")

        img_base64 = self._encode_image_for_vision(image)

        max_attempts = max(8, len(self.api_keys) * 3)
        attempt = 0
        with self._lock:
            default_key_idx = self.current_key_idx
        local_key_idx = (preferred_key_idx if preferred_key_idx is not None else default_key_idx) % len(self.api_keys)
        use_anti_recitation = False
        recitation_count = 0
        active_model = self.model
        model_overload_hits = 0

        while attempt < max_attempts:
            attempt += 1
            key = self.api_keys[local_key_idx]
            key_num = local_key_idx + 1

            mode_str = " (Chống Recitation)" if use_anti_recitation else ""
            self.log(
                f"[Trang {page_num}] Đang xử lý bằng API {key_num} với model {active_model}{mode_str}...",
                "info"
            )
            start_time = time.time()

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{active_model}:generateContent"
            headers = {
                "Content-Type": "application/json",
                "X-goog-api-key": key
            }

            if not use_anti_recitation:
                user_prompt = (
                    f"Hãy đọc và số hóa đầy đủ trang sách/đề thi toán số {page_num} này theo quy tắc JSON đã nêu. "
                    f"Trình bày các bài toán thực tế rõ ràng, bọc đầy đủ biểu thức và số đo trong $...$."
                )
            else:
                user_prompt = (
                    f"Hãy số hóa trang đề thi toán số {page_num} này thành JSON: {{\"markdown\": string, \"figures\": []}}. "
                    f"Quy tắc quan trọng: Với các bài toán thực tế có lời văn, hãy trình bày cấu trúc rõ ràng: "
                    f"mỗi câu văn hoặc số liệu đo lường viết trên một dòng riêng biệt, công thức bọc trong $...$. "
                    f"Gắn thẻ [HINH_X] tương ứng vị trí các hình vẽ."
                )

            gen_config: Dict[str, Any] = {
                "responseMimeType": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": 16384
            }
            if self._schema_supported:
                gen_config["responseSchema"] = RESPONSE_SCHEMA

            payload = {
                "systemInstruction": {
                    "parts": [{"text": SYSTEM_PROMPT}]
                },
                "contents": [
                    {
                        "parts": [
                            {"text": user_prompt},
                            {
                                "inlineData": {
                                    "mimeType": "image/jpeg",
                                    "data": img_base64
                                }
                            }
                        ]
                    }
                ],
                "generationConfig": gen_config
            }

            try:
                is_heavy_thinking = any(tag in active_model for tag in ("hydrogen", "pro", "neon", "carbon"))
                req_timeout = 150 if is_heavy_thinking else 60
                response = requests.post(url, headers=headers, json=payload, timeout=req_timeout)
                elapsed = time.time() - start_time

                if response.status_code == 200:
                    resp_json = response.json()
                    candidates = resp_json.get("candidates", [])
                    if not candidates:
                        prompt_feedback = resp_json.get("promptFeedback", {})
                        block_reason = prompt_feedback.get("blockReason", "Nội dung bị chặn")
                        self.log(f"[Trang {page_num}] Google API chặn yêu cầu ({block_reason}).", "warning")
                        local_key_idx = (local_key_idx + 1) % len(self.api_keys)
                        time.sleep(2)
                        continue

                    cand = candidates[0]
                    finish_reason = cand.get("finishReason", "")
                    content = cand.get("content", {})
                    parts = content.get("parts", [])

                    # Nếu trang quá dày chạm trần MAX_TOKENS -> tự động chia đôi trang để không mất nửa cuối!
                    if finish_reason == "MAX_TOKENS" and recursion_depth < 1:
                        self.log(
                            f"[Trang {page_num}] ⚠️ Trang có mật độ chữ/công thức cực lớn (chạm trần MAX_TOKENS). "
                            f"Đang tự động chia đôi Nửa trên / Nửa dưới để không sót nội dung...",
                            "warning"
                        )
                        return self._process_halved_page(image, page_num, local_key_idx, recursion_depth=recursion_depth + 1)

                    raw_text = _extract_non_thought_text(parts)

                    if not raw_text:
                        if finish_reason == "RECITATION":
                            recitation_count += 1
                            self.log(
                                f"[Trang {page_num}] ⚠️ Phát hiện bộ lọc bản quyền Google (Recitation Filter). Đang kích hoạt chế độ chống Recitation...",
                                "warning"
                            )
                            use_anti_recitation = True
                            if recitation_count >= 2:
                                if recursion_depth < 1:
                                    self.log(
                                        f"[Trang {page_num}] ✂ Tự động chia nửa trang (Top/Bottom) để vượt triệt để bộ lọc Recitation...",
                                        "info"
                                    )
                                    return self._process_halved_page(image, page_num, local_key_idx, recursion_depth=recursion_depth + 1)
                                else:
                                    local_key_idx = (local_key_idx + 1) % len(self.api_keys)
                                    continue
                            time.sleep(1)
                            continue
                        elif finish_reason == "SAFETY":
                            self.log(f"[Trang {page_num}] ⚠️ Google API từ chối do chính sách an toàn (SAFETY).", "error")
                            local_key_idx = (local_key_idx + 1) % len(self.api_keys)
                            time.sleep(2)
                            continue
                        else:
                            self.log(f"[Trang {page_num}] API phản hồi không có nội dung (finishReason: {finish_reason}).", "warning")
                            local_key_idx = (local_key_idx + 1) % len(self.api_keys)
                            time.sleep(2)
                            continue

                    self.log(
                        f"[Trang {page_num}] Chuyển đổi thành công bằng API {key_num} với model {active_model} ({elapsed:.1f} giây).",
                        "success"
                    )

                    if elapsed >= self.slow_threshold and len(self.api_keys) > 1:
                        self.rotate_to_next_key(f"[Trang {page_num}] Mất {elapsed:.1f}s - chậm hơn bình thường (ngưỡng {self.slow_threshold}s).")

                    return self._clean_and_parse_json(raw_text)

                elif response.status_code in (429, 503):
                    model_overload_hits += 1
                    err_label = "chạm hạn mức (429)" if response.status_code == 429 else "máy chủ model đang quá tải (503 High Demand)"
                    self.log(f"[Trang {page_num}] API {key_num} {err_label} trên '{active_model}'.", "warning")
                    local_key_idx = (local_key_idx + 1) % len(self.api_keys)

                    # Nếu model hiện tại quá tải / hết hạn mức liên tiếp 2 lần -> tự hạ tạm sang model dự phòng cho trang này
                    if model_overload_hits >= 2:
                        next_m = self._next_fallback_model(active_model)
                        if next_m:
                            self.log(
                                f"[Trang {page_num}] 🔄 '{active_model}' đang bận/hết quota, tự động chuyển dự phòng sang '{next_m}' cho trang này...",
                                "warning"
                            )
                            active_model = next_m
                            model_overload_hits = 0
                            time.sleep(1.5)
                            continue

                    wait_time = min(10.0, 2.5 * attempt)
                    self.log(f"[Trang {page_num}] Chuyển sang API {local_key_idx + 1}, tạm dừng {wait_time:.1f}s...", "info")
                    time.sleep(wait_time)
                elif response.status_code == 400 and self._schema_supported and "responseSchema" in response.text:
                    self.log(f"[Trang {page_num}] Model không hỗ trợ responseSchema, tự động tắt schema và thử lại...", "warning")
                    self._schema_supported = False
                    continue
                else:
                    err_text = response.text[:150]
                    self.log(f"[Trang {page_num}] API {key_num} báo lỗi HTTP {response.status_code}: {err_text}", "error")
                    if response.status_code == 404 and ("not found" in err_text.lower() or "no longer available" in err_text.lower()):
                        fallback_model = self._next_fallback_model(active_model) or "gemini-3.5-flash-lite"
                        self.log(f"[Trang {page_num}] 🔄 Model '{active_model}' không còn khả dụng, tự động chuyển sang '{fallback_model}'...", "warning")
                        active_model = fallback_model
                        self.model = fallback_model
                    local_key_idx = (local_key_idx + 1) % len(self.api_keys)
                    time.sleep(2)

            except requests.exceptions.Timeout:
                model_overload_hits += 1
                self.log(f"[Trang {page_num}] API {key_num} quá thời gian chờ trên '{active_model}' (Timeout sau {req_timeout}s).", "error")
                local_key_idx = (local_key_idx + 1) % len(self.api_keys)
                if model_overload_hits >= 2:
                    next_m = self._next_fallback_model(active_model)
                    if next_m:
                        self.log(f"[Trang {page_num}] 🔄 Timeout liên tiếp trên '{active_model}', tự động chuyển sang '{next_m}'...", "warning")
                        active_model = next_m
                        model_overload_hits = 0
            except Exception as e:
                self.log(f"[Trang {page_num}] Lỗi xử lý API {key_num}: {str(e)}", "error")
                local_key_idx = (local_key_idx + 1) % len(self.api_keys)
                time.sleep(2)

        raise RuntimeError(f"Không thể xử lý trang {page_num} sau nhiều lần thử với tất cả API keys.")

    def _process_halved_page(
        self,
        image: Image.Image,
        page_num: int,
        preferred_key_idx: int,
        recursion_depth: int = 1
    ) -> Dict[str, Any]:
        """
        Chia trang theo chiều dọc (Top half / Bottom half) để vượt qua bộ lọc Recitation hoặc giới hạn MAX_TOKENS.
        Tự động mapping tọa độ box_2d của nửa dưới về tọa độ 0..1000 của toàn trang.
        """
        w, h = image.size
        split_y = int(h * 0.50)
        top_img = image.crop((0, 0, w, min(h, split_y + 15)))
        bot_img = image.crop((0, max(0, split_y - 15), w, h))

        self.log(f"[Trang {page_num}] 📖 Đang bóc tách Nửa trên...", "info")
        resp_top = self.process_page_image(top_img, page_num, preferred_key_idx=preferred_key_idx, recursion_depth=recursion_depth)

        self.log(f"[Trang {page_num}] 📖 Đang bóc tách Nửa dưới...", "info")
        resp_bot = self.process_page_image(bot_img, page_num, preferred_key_idx=preferred_key_idx, recursion_depth=recursion_depth)

        md_top = resp_top.get("markdown", "").strip()
        md_bot = resp_bot.get("markdown", "").strip()
        figs_top = resp_top.get("figures", [])
        figs_bot = resp_bot.get("figures", [])

        h_bot = h - max(0, split_y - 15)
        y_offset_px = max(0, split_y - 15)

        mapped_figs_bot = []
        top_count = len(figs_top)
        for idx, fig in enumerate(figs_bot, 1):
            old_id = fig.get("id", f"HINH_{idx}")
            new_id = f"HINH_{top_count + idx}"
            fig["id"] = new_id
            md_bot = md_bot.replace(f"[{old_id}]", f"[{new_id}]")

            ymin, xmin, ymax, xmax = fig.get("box_2d", [0, 0, 1000, 1000])
            ymin_px = y_offset_px + (ymin / 1000.0) * h_bot
            ymax_px = y_offset_px + (ymax / 1000.0) * h_bot
            fig["box_2d"] = [
                min(1000, max(0, (ymin_px / h) * 1000.0)),
                xmin,
                min(1000, max(0, (ymax_px / h) * 1000.0)),
                xmax
            ]
            mapped_figs_bot.append(fig)

        combined_md = f"{md_top}\n\n{md_bot}" if md_top and md_bot else (md_top or md_bot)
        combined_figs = figs_top + mapped_figs_bot

        self.log(f"[Trang {page_num}] ✅ Đã ghép nối thành công 2 nửa trang ({len(combined_figs)} hình vẽ).", "success")
        return {
            "markdown": combined_md,
            "figures": combined_figs
        }

    @staticmethod
    def _fix_json_latex_escapes(text: str) -> str:
        r"""
        Fixes unescaped LaTeX commands in JSON strings where single backslashes collide
        with standard JSON escape codes (\t, \f, \b, \r, \n).
        """
        latex_cmds = (
            r'text|textbf|textit|texttt|tfrac|tan|tanh|theta|times|to|tau|top|triangle|thickapprox|thicksim|tilde|tag|'
            r'dfrac|frac|forall|flat|footnotesize|'
            r'bar|beta|begin|binom|mathbf|boldsymbol|bullet|bot|bmod|box|Box|breve|bigcap|bigcup|bigodot|bigoplus|bigotimes|'
            r'right|rho|rangle|rightarrow|Rightarrow|rfloor|rceil|Re|'
            r'nu|not|natural|newline|nabla|neq|neg|notin|normalsize|nonumber'
        )
        pattern = rf'(?<!\\)\\({latex_cmds})\b'
        return re.sub(pattern, r'\\\\\1', text)

    @staticmethod
    def _unescape_double_escaped_newlines(md_text: str) -> str:
        r"""
        Khôi phục ký tự xuống dòng thực (\n) khi model trả về chuỗi '\\n' bị escape kép trong JSON,
        nhưng bảo vệ tuyệt đối 100% các lệnh LaTeX bắt đầu bằng \n (\neq, \not, \nu, \nabla, \ni...).
        """
        if not md_text or "\\n" not in md_text:
            return md_text
        latex_n_cmds = (
            r'neq|ne|not|notin|nu|nabla|neg|natural|newline|normalsize|nonumber|ni|'
            r'nmid|nparallel|nless|ngtr|nleq|ngeq|nleqslant|ngeqslant|nsubseteq|nsupseteq|'
            r'nsim|ncong|nvdash|nvDash|ntriangleleft|ntriangleright|noindent|newpage|nobreakspace'
        )
        return re.sub(rf'(?<!\\)\\n(?!(?:{latex_n_cmds})\b)', '\n', md_text)

    def _clean_and_parse_json(self, raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:]
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

        cleaned = self._fix_json_latex_escapes(cleaned)

        try:
            data = json.loads(cleaned)
            if isinstance(data, dict):
                md_out = self._unescape_double_escaped_newlines(data.get("markdown", ""))
                return {
                    "markdown": md_out,
                    "figures": data.get("figures", [])
                }
        except Exception as e:
            logger.debug(f"json.loads failed on cleaned response, trying fallback: {e}")

        figures = []
        fig_match = re.search(r'"figures"\s*:\s*(\[\s*\{.*?\}\s*\])', cleaned, flags=re.DOTALL)
        if fig_match:
            try:
                figures = json.loads(fig_match.group(1))
            except Exception as e:
                logger.debug(f"Regex figures json parse failed: {e}")

        md_match = re.search(r'"markdown"\s*:\s*"(.*?)"(?:\s*,\s*"figures"|\s*\}\s*$)', cleaned, flags=re.DOTALL)
        if not md_match:
            md_match = re.search(r'"markdown"\s*:\s*"(.*)"\s*\}\s*$', cleaned, flags=re.DOTALL)

        if md_match:
            md_text = md_match.group(1)
            md_text = self._unescape_double_escaped_newlines(md_text).replace(r'\"', '"')
            return {"markdown": md_text, "figures": figures}

        logger.warning("Gemini trả về văn bản tự do thay vì JSON, fallback dùng raw markdown.")
        return {
            "markdown": self._unescape_double_escaped_newlines(raw_text),
            "figures": []
        }
