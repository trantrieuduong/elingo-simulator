"""Điểm khởi chạy chính: tạo N worker thread chạy song song."""

import signal
import threading

import config
from core.logger import get_logger
from core.metrics import start_metrics_writer, stop_metrics_writer
from core.proxy import ProxySlot
from core.user_pool import UserPool
from core.worker import run_worker

logger = get_logger("MAIN")


def _build_proxy_slots() -> list[ProxySlot]:
    """Tạo danh sách ProxySlot cho từng worker theo WORKERS_PER_PROXY * số PROXY_KEYS."""
    keys = config.PROXY_KEYS
    if not keys:
        logger.warning(
            "PROXY_KEYS trống: chạy %d worker ở chế độ kết nối trực tiếp (không qua proxy).",
            config.WORKERS_PER_PROXY,
        )
        return [ProxySlot("") for _ in range(config.WORKERS_PER_PROXY)]

    shared_slots = [ProxySlot(k) for k in keys]
    return [
        slot
        for slot in shared_slots
        for _ in range(config.WORKERS_PER_PROXY)
    ]


def main() -> None:
    """Khởi động hệ thống giả lập với số lượng worker từ cấu hình."""
    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        logger.info("Nhận tín hiệu dừng (%s), đang dừng các worker...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    start_metrics_writer()
    user_pool = UserPool()
    proxy_slots = _build_proxy_slots()

    threads: list[threading.Thread] = []
    for idx, proxy in enumerate(proxy_slots, start=1):
        worker_name = f"WORKER-{idx}"
        thread = threading.Thread(
            target=run_worker,
            args=(worker_name, proxy, user_pool, stop_event),
            name=worker_name,
        )
        thread.start()
        threads.append(thread)

    logger.info("Đã khởi động %d worker.", len(threads))

    try:
        while any(t.is_alive() for t in threads):
            stop_event.wait(timeout=1.0)
    except KeyboardInterrupt:
        logger.info("Nhận KeyboardInterrupt, đang dừng các worker...")
        stop_event.set()
    finally:
        for thread in threads:
            thread.join(timeout=30.0)
        stop_metrics_writer()
        user_pool.close()
        logger.info("Hệ thống giả lập đã dừng hoàn toàn.")


if __name__ == "__main__":
    main()
