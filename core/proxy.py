"""Quản lý slot proxy (proxyxoay.shop) và thao tác đổi IP an toàn đa luồng."""

import threading
import time

import httpx

import config
from core.logger import get_logger

logger = get_logger("PROXY")

DEFAULT_PROXY_ROTATE_URL = "https://proxyxoay.shop/api/get.php?key={key}"


def _parse_proxy_http(raw_proxy: str) -> str | None:
    """Chuyển chuỗi `host:port:user:pass` từ proxyxoay.shop sang URL proxy HTTP."""
    raw = raw_proxy.strip()
    if not raw:
        return None

    parts = raw.split(":")
    if len(parts) < 2:
        return None

    host = parts[0].strip()
    port = parts[1].strip()
    if not host or not port:
        return None

    user = parts[2].strip() if len(parts) > 2 else ""
    password = parts[3].strip() if len(parts) > 3 else ""

    if user and password:
        return f"http://{user}:{password}@{host}:{port}"
    return f"http://{host}:{port}"


class ProxySlot:
    """Đại diện cho một proxy (có thể chia sẻ cho nhiều worker)."""

    def __init__(self, key: str) -> None:
        self.key = key.strip()
        self.proxy_url: str | None = None
        self.current_ip: str | None = None
        self.last_rotated_at: float = 0.0
        self._lock = threading.Lock()

    def _build_rotate_url(self) -> str:
        """Tạo URL gọi API lấy/đổi proxy theo key."""
        template = config.PROXY_ROTATE_URL.strip() or DEFAULT_PROXY_ROTATE_URL
        if "{key}" in template:
            return template.format(key=self.key)
        separator = "&" if "?" in template else "?"
        return f"{template}{separator}key={self.key}"

    def get_proxy_url(self) -> str | None:
        """Trả về URL proxy HTTP dùng cho httpx; tự lấy lần đầu nếu chưa có."""
        if not self.key:
            return None
        with self._lock:
            if self.proxy_url is None:
                self._rotate_ip_locked(wait_cooldown=False)
            return self.proxy_url

    def rotate_ip(self) -> str | None:
        """Đổi IP tôn trọng cooldown; nếu dùng chung nhiều worker thì bỏ qua khi chưa hết cooldown."""
        if not self.key:
            return None
        with self._lock:
            wait_cooldown = config.WORKERS_PER_PROXY <= 1
            return self._rotate_ip_locked(wait_cooldown=wait_cooldown)

    def _rotate_ip_locked(self, wait_cooldown: bool) -> str | None:
        """Thực hiện gọi API đổi IP trong vùng khóa."""
        if self.last_rotated_at > 0:
            elapsed = time.monotonic() - self.last_rotated_at
            remaining = config.PROXY_ROTATE_COOLDOWN - elapsed
            if remaining > 0:
                if not wait_cooldown:
                    return self.current_ip
                logger.info("Đợi %.1fs trước khi đổi IP cho key %s...", remaining, self.key[:6])
                time.sleep(remaining)

        url = self._build_rotate_url()
        try:
            response = httpx.get(url, timeout=config.REQUEST_TIMEOUT)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            logger.error("Lỗi gọi API đổi IP (%s): %s", self.key[:6], exc)
            return self.current_ip

        status = data.get("status")
        message = data.get("message", "")
        raw_proxy = data.get("proxyhttp", "")
        parsed_url = _parse_proxy_http(raw_proxy) if raw_proxy else None

        if status == 100 and parsed_url:
            self.proxy_url = parsed_url
            self.current_ip = data.get("ip") or self.current_ip
            self.last_rotated_at = time.monotonic()
            logger.info(
                "Đổi IP thành công (key=%s, ip=%s, msg=%s)",
                self.key[:6],
                self.current_ip,
                message,
            )
        else:
            logger.warning(
                "Đổi IP chưa thành công (key=%s, status=%s, msg=%s)",
                self.key[:6],
                status,
                message,
            )
            if parsed_url:
                self.proxy_url = parsed_url
            if data.get("ip"):
                self.current_ip = data["ip"]
            self.last_rotated_at = time.monotonic()

        return self.current_ip
