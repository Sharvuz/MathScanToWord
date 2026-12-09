import os
import sys
import re
import json
import base64
import time
import subprocess
import tempfile
import ast
import logging
from typing import List, Dict, Any, Optional, Tuple
from PIL import Image
import requests

logger = logging.getLogger("AIGeometryArtist")

class AIGeometryArtist:
    """
    Chuyên gia AI tái tạo và vẽ lại hình học phẳng & trực diện (2D Vector Geometry Re-creation).
    Chuyển đổi hình vẽ scan bị mờ, méo, lem mực thành hình vẽ đồ họa vector siêu nét:
    - Đường nét xanh navy (#1A237E), linewidth=2.
    - Đỉnh chấm tròn đỏ rực (#D32F2F).
    - Góc vuông có ô vuông xám nhạt (#CCCCCC) viền mảnh (#555555).
    - Tên đỉnh in nghiêng toán học ($A, B, C...$), to rõ ngoài đỉnh.
    - Nền trắng tinh khiết 100%, xuất ảnh 300 DPI.
    """

    GEOMETRY_KEYWORDS = [
        "tam giác", "tứ giác", "hình vuông", "hình chữ nhật", "hình thoi", "hình thang",
        "đường tròn", "hình tròn", "đồ thị", "hệ trục", "tọa độ", "oxy", "0xy", "oxyz",
        "hình chóp", "hình lăng trụ", "hình nón", "hình trụ", "hình cầu",
        "góc", "đường cao", "trung tuyến", "phân giác", "song song", "vuông góc",
        "tiếp tuyến", "dây cung", "cung tròn", "hình học", "vectơ", "vector"
    ]

    DANGEROUS_MODULES = {
        'os', 'sys', 'subprocess', 'shutil', 'requests', 'urllib', 'socket',
        'http', 'builtins', '__builtin__', 'importlib', 'ctypes', 'threading',
        'multiprocessing', 'signal', 'winreg', 'msvcrt', 'pathlib', 'tempfile',
        'pickle', 'pty', 'platform', 'inspect', 'pdb'
    }

    ALLOWED_MODULES = {
        'matplotlib', 'mpl_toolkits', 'numpy', 'np', 'math', 'scipy', 'shapely', 'seaborn'
    }

    DANGEROUS_FUNCTIONS = {
        'eval', 'exec', 'open', 'compile', '__import__', 'globals', 'locals',
        'getattr', 'setattr', 'delattr', 'input', 'breakpoint', 'exit', 'quit'
    }

    @classmethod
    def _is_code_safe(cls, code: str) -> Tuple[bool, str]:
        """
        Kiểm tra tĩnh AST của đoạn mã Python do AI sinh ra.
        Chặn triệt để mọi hành vi truy cập hệ thống, mạng, tệp tin hoặc gọi lệnh nguy hiểm.
        """
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return False, f"Lỗi cú pháp Python: {e}"

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_pkg = alias.name.split('.')[0]
                    if root_pkg in cls.DANGEROUS_MODULES or (root_pkg not in cls.ALLOWED_MODULES):
                        return False, f"Chặn import module không được phép: {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    root_pkg = node.module.split('.')[0]
                    if root_pkg in cls.DANGEROUS_MODULES or (root_pkg not in cls.ALLOWED_MODULES):
                        return False, f"Chặn from-import module không được phép: {node.module}"
            elif isinstance(node, ast.Call):
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name in cls.DANGEROUS_FUNCTIONS:
                    return False, f"Chặn gọi hàm nguy hiểm: {func_name}"

        return True, "Safe"

    @classmethod
    def _is_valid_image(cls, file_path: str) -> bool:
        """Kiểm tra tệp ảnh có tồn tại và đọc hợp lệ không."""
        if not os.path.exists(file_path) or os.path.getsize(file_path) < 1000:
            return False
        try:
            with Image.open(file_path) as img:
                img.verify()
            return True
        except Exception:
            return False

    @classmethod
    def is_likely_geometry(cls, description: str = "", context_text: str = "") -> bool:
        """
        Xác định xem hình vẽ có phải là hình học (cần vẽ lại) hay là ảnh chụp minh họa đời thực.
        """
        combined = f"{description} {context_text}".lower()
        # Tránh các ảnh minh họa đời thực thuần túy như tranh chân dung, tượng đài, phong cảnh
        if any(term in combined for term in ["chân dung", "tổng thống", "núi rushmore", "phong cảnh", "bản đồ địa lý"]):
            return False
        
        return any(kw in combined for kw in cls.GEOMETRY_KEYWORDS)

    @classmethod
    def redraw_figure(
        cls,
        image_path: str,
        output_path: str,
        api_keys: List[str],
        model: str = "gemini-4-hydrogen",
        description: str = "",
        context_text: str = "",
        timeout_seconds: int = 45,
        preferred_key_idx: int = 0
    ) -> Optional[str]:
        """
        Gửi ảnh crop và ngữ cảnh cho Gemini để sinh mã Python (Matplotlib),
        sau đó tự động thực thi sinh file ảnh vector PNG 300 DPI siêu nét.
        Giới hạn tối đa 2 lần thử mỗi model để tránh kẹt nhiều phút, tự động lùi nhanh sang model dự phòng.
        Trả về output_path nếu thành công, None nếu thất bại.
        """
        if not os.path.exists(image_path) or not api_keys:
            return None

        # Đọc ảnh crop và chuyển sang Base64
        try:
            with open(image_path, "rb") as f:
                img_bytes = f.read()
            img_b64 = base64.b64encode(img_bytes).decode("utf-8")
        except Exception:
            return None

        # Xây dựng prompt chuyên biệt
        context_prompt = ""
        if description or context_text:
            context_prompt = f"\nThông tin mô tả/đề bài liên quan đến hình vẽ này:\n- Mô tả hình: {description}\n- Ngữ cảnh bài toán: {context_text[:500]}\n"

        prompt = (
            "Bạn là chuyên gia đồ họa hình học sư phạm môn Toán Việt Nam.\n"
            "Hãy quan sát hình vẽ đính kèm và kết hợp thông tin bài toán dưới đây để viết một đoạn mã Python "
            "hoàn chỉnh (sử dụng thư viện matplotlib) vẽ lại chính xác 100% hình học/đồ thị này một cách trực diện, "
            "đẹp mắt và sắc nét tuyệt đối theo phong cách chuẩn sách giáo khoa Việt Nam:\n"
            f"{context_prompt}\n"
            "QUY CHUẨN THIẾT KẾ BẮT BUỘC THEO TỪNG THỂ LOẠI:\n"
            "1. NẾU LÀ HÌNH HỌC KHÔNG GIAN 3D (Hình chóp, Lăng trụ, Hình hộp, Nón, Trụ, Cầu...):\n"
            "   - QUY TẮC NÉT ĐỨT / NÉT LIỀN CỐT LÕI:\n"
            "     + TẤT CẢ các cạnh bị che khuất bên trong hoặc ở mặt sau (như cạnh đáy phía sau AB/AD, đường cao nội bộ SO/SH, đường chéo khuất...) "
            "BẮT BUỘC vẽ bằng nét đứt: linestyle='--', color='#1A237E', linewidth=1.8.\n"
            "     + Các cạnh nhìn thấy ở phía trước/bên ngoài vẽ bằng nét liền: linestyle='-', color='#1A237E', linewidth=2.0.\n"
            "   - Góc nhìn phối cảnh 3D trực quan, cân đối; các đỉnh (S, A, B, C, D...) đánh dấu bằng chấm tròn đỏ rực (#D32F2F), s=45, zorder=5.\n"
            "   - Chân đường cao hoặc vị trí vuông góc vẽ ký hiệu góc vuông 3D (hình bình hành nhỏ mô phỏng góc vuông không gian).\n\n"
            "2. NẾU LÀ ĐỒ THỊ HÀM SỐ & HỆ TRỤC TỌA ĐỘ (Oxy, Parabol, Hàm bậc 3, 4, Phân thức...):\n"
            "   - Vẽ hệ trục Ox, Oy vuông góc có mũi tên nhọn ở đầu trục (dùng ax.annotate hoặc ax.arrow).\n"
            "   - Nhãn x ở đầu trục hoành, nhãn y ở đầu trục tung, gốc tọa độ O ở vị trí thoáng, ax.set_aspect('equal') nếu phù hợp.\n"
            "   - Đường tiệm cận đứng, tiệm cận ngang: BẮT BUỘC vẽ bằng nét đứt linestyle='--', color='#D32F2F', linewidth=1.5.\n"
            "   - Đường cong đồ thị vẽ mượt mà, liên tục, color='#1A237E', linewidth=2.2.\n"
            "   - Các điểm cực đại, cực tiểu, giao điểm với trục tọa độ: chấm tròn đỏ/xanh kèm đường gióng tọa độ nét đứt xuống hai trục.\n\n"
            "3. NẾU LÀ HÌNH HỌC PHẲNG 2D (Tam giác, Tứ giác, Đường tròn...):\n"
            "   - Nét vẽ các cạnh/đường tròn: màu xanh navy đậm (#1A237E), linewidth=2.0.\n"
            "   - Tất cả các đỉnh (A, B, C, H...) là chấm tròn đỏ rực (#D32F2F), s=50, zorder=5.\n"
            "   - Góc vuông tại các vị trí vuông góc có ký hiệu ô vuông nhỏ màu xám nhạt (#CCCCCC) viền mảnh (#555555).\n"
            "   - ax.set_aspect('equal'), ax.axis('off').\n\n"
            "4. QUY CÁCH CHUNG & XUẤT ẢNH:\n"
            "   - Tên đỉnh và nhãn số đo ghi bằng ký hiệu toán in nghiêng ($A, B, C, S, O, x, y...$), fontsize=18, fontweight='bold', đặt ở vị trí thoáng ngoài hình.\n"
            "   - Nền trắng tinh khiết 100% (facecolor='white').\n"
            "   - Lưu trực tiếp ra đường dẫn file: TARGET_OUTPUT_PATH với dpi=300, bbox_inches='tight', facecolor='white', edgecolor='none'.\n\n"
            "CHỈ TRẢ VỀ DUY NHẤT một khối mã Python hoàn chỉnh trong ```python ... ```, không thêm bất kỳ văn bản giải thích nào khác."
        )

        # Xây dựng danh sách model dự phòng (ưu tiên model được chọn -> 3-flash-preview -> 3.5-flash-lite)
        candidate_models = [model]
        for fb in ("gemini-3-flash-preview", "gemini-3.5-flash-lite"):
            if fb not in candidate_models:
                candidate_models.append(fb)

        valid_keys = [k.strip() for k in api_keys if k and k.strip()]
        if not valid_keys:
            return None

        n_keys = len(valid_keys)
        start_idx = preferred_key_idx % n_keys

        # Thử gọi API theo chuỗi model dự phòng (tối đa 2 key mỗi model để không bị treo 10 phút)
        for m_idx, active_model in enumerate(candidate_models):
            is_thinking = any(t in active_model for t in ("hydrogen", "pro", "neon", "carbon"))
            per_req_timeout = min(timeout_seconds, 45) if is_thinking else min(timeout_seconds, 25)
            max_tries_this_model = 1 if (m_idx == 0 and is_thinking and n_keys > 1) else min(2, n_keys)
            # Cho model đầu tiên thử tối đa 2 key, nhưng nếu timeout/503/429 thì lùi model ngay lập tức
            max_tries_this_model = min(2, n_keys)

            for attempt in range(max_tries_this_model):
                key = valid_keys[(start_idx + m_idx * 2 + attempt) % n_keys]
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{active_model}:generateContent"
                headers = {"Content-Type": "application/json", "X-goog-api-key": key}
                payload = {
                    "contents": [{
                        "parts": [
                            {"text": prompt},
                            {"inlineData": {"mimeType": "image/png", "data": img_b64}}
                        ]
                    }],
                    "generationConfig": {
                        "temperature": 0.1,
                        "maxOutputTokens": 8192
                    }
                }

                try:
                    resp = requests.post(url, headers=headers, json=payload, timeout=per_req_timeout)
                    if resp.status_code in (404, 429, 503):
                        logger.warning(f"AI Figure Artist: '{active_model}' trả về HTTP {resp.status_code}, chuyển nhanh...")
                        # 404 hoặc 503 ở model nặng -> nhảy sang model dự phòng luôn thay vì chờ thêm
                        if resp.status_code == 404 or is_thinking:
                            break
                        time.sleep(0.8)
                        continue
                    if resp.status_code != 200:
                        continue

                    resp_data = resp.json()
                    candidates = resp_data.get("candidates", [])
                    if not candidates:
                        continue

                    # Lọc bỏ phần thought nháp của Thinking Model (gemini-4-hydrogen, gemini-3.1-pro...)
                    parts = candidates[0].get("content", {}).get("parts", [])
                    non_thought_texts = [p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought") and p.get("text")]
                    text_content = "".join(non_thought_texts) if non_thought_texts else "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text"))

                    code_match = re.search(r"```python(.*?)```", text_content, re.DOTALL)
                    python_code = code_match.group(1).strip() if code_match else text_content.strip()

                    if not python_code or "matplotlib" not in python_code:
                        continue

                    # Thay thế đường dẫn lưu file đích
                    norm_out_path = os.path.abspath(output_path).replace("\\", "/")
                    if "TARGET_OUTPUT_PATH" in python_code:
                        python_code = python_code.replace("TARGET_OUTPUT_PATH", norm_out_path)
                    else:
                        python_code = re.sub(
                            r"plt\.savefig\s*\(\s*['\"][^'\"]+['\"]",
                            f"plt.savefig('{norm_out_path}'",
                            python_code
                        )

                    # Thực thi mã Python an toàn trong tiến trình con
                    success = cls._execute_render_script(python_code, output_path)
                    if success and cls._is_valid_image(output_path):
                        return output_path

                except requests.exceptions.Timeout:
                    logger.warning(f"AI Figure Artist: '{active_model}' timeout sau {per_req_timeout}s -> chuyển sang model nhanh hơn...")
                    break
                except Exception as e:
                    logger.warning(f"Lỗi khi xử lý response vẽ hình ({active_model}): {e}")
                    continue

        return None

    @classmethod
    def _execute_render_script(cls, python_code: str, expected_output_path: str) -> bool:
        """
        Thực thi đoạn mã vẽ Matplotlib trong môi trường sandbox với kiểm tra AST và timeout an toàn.
        """
        # 1. Kiểm tra an toàn trước khi thực thi
        is_safe, reason = cls._is_code_safe(python_code)
        if not is_safe:
            logger.warning(f"AI Figure Artist: Đoạn mã bị từ chối thực thi vì lý do an toàn ({reason})")
            return False

        # 2. Bổ sung headless backend Agg và vô hiệu hóa plt.show() để tránh treo GUI
        safe_wrapped_code = (
            "import matplotlib\n"
            "matplotlib.use('Agg')\n"
            "import matplotlib.pyplot as plt\n"
            "plt.show = lambda *args, **kwargs: None\n\n"
            + python_code
        )

        os.makedirs(os.path.dirname(os.path.abspath(expected_output_path)), exist_ok=True)
        temp_file = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".py", encoding="utf-8", delete=False) as tf:
                temp_file = tf.name
                tf.write(safe_wrapped_code)

            python_exe = sys.executable
            if getattr(sys, "frozen", False):
                cmd = [python_exe, "--render-figure", temp_file]
            else:
                cmd = [python_exe, temp_file]

            run_kwargs = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "text": True,
                "timeout": 18,
            }
            if os.name == "nt":
                run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            # Gọi tiến trình con chạy script ẩn (không nháy CMD, không nhân bản GUI .exe)
            result = subprocess.run(cmd, **run_kwargs)

            if result.returncode == 0 and os.path.exists(expected_output_path):
                return True
            else:
                if result.returncode != 0:
                    logger.warning(f"AI Figure Artist script runtime error (code {result.returncode}): {result.stderr[:300]}")
                return False
        except subprocess.TimeoutExpired:
            logger.warning("AI Figure Artist: Script vẽ hình quá thời gian chờ (Timeout sau 18s).")
            return False
        except Exception as e:
            logger.warning(f"AI Figure Artist execute error: {e}")
            return False
        finally:
            if temp_file and os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except Exception:
                    pass
