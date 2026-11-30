"""STOMP 1.2 client tối giản chạy trên WebSocket (hỗ trợ HTTP proxy)."""

import json
import time
from typing import Any
from urllib.parse import urlparse

import websocket

import config
from core.logger import get_logger
from core.proxy import ProxySlot

logger = get_logger("STOMP_CLIENT")


def _build_ws_url() -> str:
    """Chuyển BASE_URL HTTP/HTTPS sang URL WebSocket /ws."""
    base = config.BASE_URL.rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base[len("https://"):] + "/ws"
    if base.startswith("http://"):
        return "ws://" + base[len("http://"):] + "/ws"
    return base + "/ws"


def _parse_proxy_kwargs(proxy: ProxySlot | None) -> dict[str, Any]:
    """Chuyển proxy_url sang tham số cho websocket.create_connection."""
    if proxy is None:
        return {}
    proxy_url = proxy.get_proxy_url()
    if not proxy_url:
        return {}

    parsed = urlparse(proxy_url)
    kwargs: dict[str, Any] = {
        "proxy_type": "http",
        "http_proxy_host": parsed.hostname,
        "http_proxy_port": parsed.port,
    }
    if parsed.username and parsed.password:
        kwargs["http_proxy_auth"] = (parsed.username, parsed.password)
    return kwargs


def _encode_frame(command: str, headers: dict[str, str], body: str = "") -> str:
    """Đóng gói một STOMP frame kết thúc bằng ký tự NULL."""
    lines = [command]
    for key, value in headers.items():
        lines.append(f"{key}:{value}")
    lines.append("")
    lines.append(body)
    return "\n".join(lines) + "\x00"


def _decode_frame(raw: str) -> tuple[str, dict[str, str], str]:
    """Giải mã một STOMP frame thô thành (command, headers, body)."""
    cleaned = raw.rstrip("\x00").lstrip("\r\n")
    if not cleaned:
        return ("", {}, "")

    head, _, body = cleaned.partition("\n\n")
    if not body and "\r\n\r\n" in cleaned:
        head, _, body = cleaned.partition("\r\n\r\n")

    lines = head.splitlines()
    command = lines[0].strip() if lines else ""
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip()] = v.strip()
    return (command, headers, body)


class StompClient:
    """Client STOMP đồng bộ dùng cho đấu trường từ."""

    def __init__(self, access_token: str, proxy: ProxySlot | None = None) -> None:
        self.access_token = access_token
        self.proxy = proxy
        self.ws: websocket.WebSocket | None = None
        self._sub_counter = 0

    def connect(self, timeout: float = 15.0) -> bool:
        """Mở kết nối WebSocket và thực hiện bắt tay STOMP CONNECT."""
        ws_url = _build_ws_url()
        proxy_kwargs = _parse_proxy_kwargs(self.proxy)
        try:
            self.ws = websocket.create_connection(
                ws_url,
                timeout=timeout,
                **proxy_kwargs,
            )
            connect_frame = _encode_frame(
                "CONNECT",
                {
                    "accept-version": "1.2",
                    "heart-beat": "0,0",
                    "Authorization": f"Bearer {self.access_token}",
                },
            )
            self.ws.send(connect_frame)

            raw = self.ws.recv()
            cmd, _, _ = _decode_frame(str(raw))
            if cmd != "CONNECTED":
                logger.warning("STOMP CONNECT không thành công (cmd=%s)", cmd)
                self.close()
                return False
            return True
        except Exception as exc:
            logger.warning("Lỗi kết nối STOMP %s: %s", ws_url, exc)
            self.close()
            return False

    def subscribe(self, destination: str) -> None:
        """Đăng ký lắng nghe một destination STOMP."""
        if self.ws is None:
            return
        self._sub_counter += 1
        frame = _encode_frame(
            "SUBSCRIBE",
            {"id": f"sub-{self._sub_counter}", "destination": destination},
        )
        self.ws.send(frame)

    def send_json(self, destination: str, payload: dict[str, Any]) -> None:
        """Gửi JSON payload tới một destination STOMP."""
        if self.ws is None:
            return
        body = json.dumps(payload, ensure_ascii=False)
        frame = _encode_frame(
            "SEND",
            {
                "destination": destination,
                "content-type": "application/json",
            },
            body=body,
        )
        self.ws.send(frame)

    def receive_event(self, timeout: float = 1.0) -> dict[str, Any] | None:
        """Đọc một MESSAGE frame và parse JSON body; trả về None nếu timeout/heartbeat."""
        if self.ws is None:
            return None
        self.ws.settimeout(timeout)
        try:
            raw = self.ws.recv()
        except websocket.WebSocketTimeoutException:
            return None
        except Exception:
            return None

        if not raw or raw == "\n" or raw == "\r\n":
            return None

        cmd, _, body = _decode_frame(str(raw))
        if cmd != "MESSAGE" or not body:
            return None

        try:
            data = json.loads(body)
            return data if isinstance(data, dict) else None
        except ValueError:
            return None

    def close(self) -> None:
        """Gửi DISCONNECT và đóng WebSocket."""
        if self.ws is not None:
            try:
                self.ws.send(_encode_frame("DISCONNECT", {}))
            except Exception:
                pass
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None
