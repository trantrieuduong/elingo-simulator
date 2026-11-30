"""Cấu hình logging chuẩn cho toàn bộ trình giả lập."""

from datetime import datetime
import logging
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
_CONFIGURED = False


def setup_logging(level: int = logging.INFO) -> None:
    """Khởi tạo cấu hình logging ra console và file log."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    log_filename = f"simulator_{datetime.now().strftime('%Y-%m-%d')}.log"
    file_handler = logging.FileHandler(LOG_DIR / log_filename, encoding="utf-8")
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Trả về logger theo tên (tự cấu hình nếu chưa được khởi tạo)."""
    setup_logging()
    return logging.getLogger(name)
