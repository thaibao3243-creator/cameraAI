import os
import shutil
from datetime import datetime, timedelta

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "events")
os.makedirs(UPLOAD_DIR, exist_ok=True)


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
