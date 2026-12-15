import os
import shutil
from datetime import datetime, timedelta

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_UPLOAD_DIR = os.path.join(BASE_DIR, "static", "events")
TMP_UPLOAD_DIR = "/tmp/events"


def _resolve_upload_dir() -> str:
    if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        try:
            os.makedirs(TMP_UPLOAD_DIR, exist_ok=True)
            return TMP_UPLOAD_DIR
        except OSError:
            return TMP_UPLOAD_DIR
    try:
        os.makedirs(DEFAULT_UPLOAD_DIR, exist_ok=True)
        return DEFAULT_UPLOAD_DIR
    except OSError:
        os.makedirs(TMP_UPLOAD_DIR, exist_ok=True)
        return TMP_UPLOAD_DIR


UPLOAD_DIR = _resolve_upload_dir()


class StorageService:
    @staticmethod
    async def save_grid_image(image_bytes: bytes, event_id: str) -> str:
        """
        Lưu ảnh bằng chứng 3x2 vào thư mục tĩnh local và trả về URL tương đối.
        """
        date_str = datetime.now().strftime("%Y-%m-%d")
        day_dir = os.path.join(UPLOAD_DIR, date_str)
        os.makedirs(day_dir, exist_ok=True)

        file_name = f"{event_id}.jpg"
        file_path = os.path.join(day_dir, file_name)

        with open(file_path, "wb") as f:
            f.write(image_bytes)

        return f"/static/events/{date_str}/{file_name}"

    @staticmethod
    def cleanup_old_events(days: int = 7) -> int:
        """Xóa các thư mục ảnh bằng chứng cũ hơn `days` ngày."""
        if not os.path.exists(UPLOAD_DIR):
            return 0
        cutoff = datetime.now() - timedelta(days=days)
        removed = 0
        for entry in os.listdir(UPLOAD_DIR):
            entry_path = os.path.join(UPLOAD_DIR, entry)
            if not os.path.isdir(entry_path):
                continue
            try:
                folder_date = datetime.strptime(entry, "%Y-%m-%d")
                if folder_date < cutoff:
                    shutil.rmtree(entry_path, ignore_errors=True)
                    removed += 1
            except ValueError:
                continue
        return removed
