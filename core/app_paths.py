import os
import sys

IS_FROZEN = bool(getattr(sys, "frozen", False))

if IS_FROZEN:
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    RESOURCE_DIR = APP_DIR


def app_path(*parts: str) -> str:
    """Đường dẫn tới file/thư mục dữ liệu đọc-ghi cạnh ứng dụng (config.json, output/, cache/)."""
    return os.path.join(APP_DIR, *parts)


def resource_path(*parts: str) -> str:
    """Đường dẫn tới tài nguyên tĩnh đi kèm gói cài đặt (config.example.json, README.md, HDSD.md)."""
    cand = os.path.join(RESOURCE_DIR, *parts)
    if os.path.exists(cand):
        return cand
    return os.path.join(APP_DIR, *parts)


def is_valid_api_key_format(key: str) -> bool:
    """Kiểm tra nhanh chuỗi API key không phải giá trị mẫu hoặc rỗng."""
    if not key or not isinstance(key, str):
        return False
    k = key.strip()
    if len(k) < 15:
        return False
    upper_k = k.upper()
    if upper_k.startswith("YOUR_") or "API_KEY" in upper_k or "EXAMPLE" in upper_k:
        return False
    return True
