"""Vòng lặp thực thi của một worker."""

import threading

from core.logger import get_logger
from core.proxy import ProxySlot
from core.session import run_session
from core.user_pool import UserPool

logger = get_logger("WORKER")


def run_worker(
    worker_name: str,
    proxy: ProxySlot,
    user_pool: UserPool,
    stop_event: threading.Event,
) -> None:
    """Vòng lặp lấy user -> chạy session -> nhả user -> đổi IP proxy."""
    logger.info("[%s] Khởi động worker", worker_name)

    while not stop_event.is_set():
        user = None
        try:
            user = user_pool.acquire()
            if user is None:
                logger.warning("[%s] Không còn user khả dụng, đợi 5s...", worker_name)
                stop_event.wait(timeout=5.0)
                continue

            login_ok = run_session(
                user=user,
                proxy=proxy,
                worker_name=worker_name,
                stop_event=stop_event,
            )
            if login_ok:
                user_pool.reset_failed_logins(user)
            else:
                user_pool.mark_failed_login(user)
        except Exception as exc:
            logger.exception("[%s] Lỗi không mong muốn trong vòng lặp worker: %s", worker_name, exc)
            stop_event.wait(timeout=5.0)
        finally:
            if user is not None:
                try:
                    user_pool.release(user)
                except Exception as exc:
                    logger.error(
                        "[%s] Lỗi nhả khóa user %s: %s",
                        worker_name,
                        user.get("username"),
                        exc,
                    )

        if not stop_event.is_set():
            proxy.rotate_ip()

    logger.info("[%s] Đã dừng worker", worker_name)
