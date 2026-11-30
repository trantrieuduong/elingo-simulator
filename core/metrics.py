"""Ghi nhận metric cho từng request vào MongoDB qua hàng đợi và writer thread."""

import queue
import threading
from typing import Any

from pymongo import MongoClient

import config
from core.logger import get_logger

logger = get_logger("METRICS")

_METRIC_QUEUE: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=10000)
_WRITER_THREAD: threading.Thread | None = None
_LOCK = threading.Lock()


def _writer_loop() -> None:
    """Đọc batch metric từ hàng đợi và ghi vào MongoDB."""
    client: MongoClient = MongoClient(config.MONGO_URI)
    collection = client[config.MONGO_DB]["request_metrics"]
    collection.create_index("ts")
    collection.create_index([("module", 1), ("path_template", 1), ("ts", 1)])

    try:
        while True:
            item = _METRIC_QUEUE.get()
            if item is None:
                break

            batch = [item]
            while len(batch) < 100:
                try:
                    nxt = _METRIC_QUEUE.get_nowait()
                except queue.Empty:
                    break
                if nxt is None:
                    if batch:
                        collection.insert_many(batch, ordered=False)
                    return
                batch.append(nxt)

            try:
                collection.insert_many(batch, ordered=False)
            except Exception as exc:
                logger.error("Lỗi ghi batch metric vào MongoDB: %s", exc)
    finally:
        client.close()


def start_metrics_writer() -> None:
    """Khởi động writer thread nền nếu chưa chạy."""
    global _WRITER_THREAD
    with _LOCK:
        if _WRITER_THREAD is not None and _WRITER_THREAD.is_alive():
            return
        _WRITER_THREAD = threading.Thread(
            target=_writer_loop,
            name="METRICS-WRITER",
            daemon=True,
        )
        _WRITER_THREAD.start()


def stop_metrics_writer() -> None:
    """Gửi tín hiệu dừng và chờ writer thread ghi nốt dữ liệu còn lại."""
    with _LOCK:
        if _WRITER_THREAD is None or not _WRITER_THREAD.is_alive():
            return
        _METRIC_QUEUE.put(None)
        _WRITER_THREAD.join(timeout=5.0)


def record_metric(metric: dict[str, Any]) -> None:
    """Đẩy một bản ghi metric vào hàng đợi (không chặn luồng gọi)."""
    start_metrics_writer()
    try:
        _METRIC_QUEUE.put_nowait(metric)
    except queue.Full:
        logger.warning("Hàng đợi metric đầy, bỏ qua 1 bản ghi.")
