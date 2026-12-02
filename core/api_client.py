"""Client HTTP đồng bộ sử dụng httpx.Client kèm proxy, JWT và ghi metric."""

from datetime import datetime, timezone
import time
from typing import Any

import httpx

import config
from core.logger import get_logger
from core.metrics import record_metric
from core.proxy import ProxySlot

logger = get_logger("API_CLIENT")

MAX_429_RETRIES = 3


class ApiClient:
    """Bọc httpx.Client cho một session của user."""

    def __init__(self, proxy: ProxySlot | None, user: dict[str, Any]) -> None:
        self.proxy = proxy
        self.user = user
        self.token: str | None = None
        proxy_url = proxy.get_proxy_url() if proxy is not None else None
        self.client = httpx.Client(
            base_url=config.BASE_URL.rstrip("/"),
            proxy=proxy_url,
            timeout=config.REQUEST_TIMEOUT,
        )

    def __enter__(self) -> "ApiClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _extract_access_token(self, response: httpx.Response) -> str | None:
        """Lấy accessToken từ payload ApiResponse<AuthenticationResponse>."""
        try:
            payload = response.json()
        except ValueError:
            return None
        if not payload.get("success"):
            return None
        data = payload.get("data")
        if isinstance(data, dict):
            return data.get("accessToken")
        return None

    def clear_auth(self) -> None:
        """Xóa accessToken và toàn bộ cookie xác thực hiện tại."""
        self.token = None
        self.client.cookies.clear()

    def switch_user(self, user: dict[str, Any]) -> None:
        """Chuyển sang tài khoản mới và xóa token/cookie của tài khoản cũ."""
        self.clear_auth()
        self.user = user

    def login(self) -> bool:
        """Đăng nhập bằng username/password và lưu JWT accessToken."""
        self.clear_auth()
        username = self.user.get("username", "")
        password = self.user.get("password", "")
        response = self.request(
            "POST",
            "/auth/login",
            path_template="/auth/login",
            module="auth",
            _skip_auth_retry=True,
            _no_auth=True,
            json={"username": username, "password": password},
        )
        if response is None or response.status_code != 200:
            status = response.status_code if response is not None else "NETWORK_ERROR"
            logger.warning("Đăng nhập thất bại (user=%s, status=%s)", username, status)
            return False

        token = self._extract_access_token(response)
        if not token:
            logger.warning("Không tìm thấy accessToken trong response login (user=%s)", username)
            return False

        self.token = token
        return True

    def refresh_access_token(self) -> bool:
        """Làm mới accessToken bằng cookie refresh_token."""
        response = self.request(
            "POST",
            "/auth/refresh",
            path_template="/auth/refresh",
            module="auth",
            _skip_auth_retry=True,
            _no_auth=True,
        )
        if response is None or response.status_code != 200:
            return False

        token = self._extract_access_token(response)
        if not token:
            return False

        self.token = token
        return True

    def logout(self) -> None:
        """Đăng xuất và xóa token, cookie hiện tại."""
        try:
            self.request(
                "POST",
                "/auth/logout",
                path_template="/auth/logout",
                module="auth",
                _skip_auth_retry=True,
            )
        finally:
            self.clear_auth()

    def _record(
        self,
        *,
        module: str,
        method: str,
        path_template: str,
        status: int | None,
        latency_ms: float,
        error: str | None,
    ) -> None:
        """Ghi nhận 1 dòng metric cho request."""
        record_metric(
            {
                "ts": datetime.now(timezone.utc),
                "user": self.user.get("username", ""),
                "module": module,
                "method": method,
                "path_template": path_template,
                "status": status,
                "latency_ms": round(latency_ms, 2),
                "error": error,
                "proxy_ip": self.proxy.current_ip if self.proxy is not None else None,
            }
        )

    def request(
        self,
        method: str,
        path: str,
        path_template: str | None = None,
        module: str = "",
        _skip_auth_retry: bool = False,
        _no_auth: bool = False,
        **kwargs: Any,
    ) -> httpx.Response | None:
        """Gửi request, xử lý 429/401, đo thời gian và ghi metric."""
        template = path_template or path
        username = self.user.get("username", "")
        base_headers = dict(kwargs.pop("headers", None) or {})

        for attempt in range(MAX_429_RETRIES + 1):
            headers = dict(base_headers)
            if self.token and not _no_auth:
                headers.setdefault("Authorization", f"Bearer {self.token}")

            start = time.perf_counter()
            try:
                response = self.client.request(method, path, headers=headers, **kwargs)
                latency_ms = (time.perf_counter() - start) * 1000
            except httpx.HTTPError as exc:
                latency_ms = (time.perf_counter() - start) * 1000
                self._record(
                    module=module,
                    method=method,
                    path_template=template,
                    status=None,
                    latency_ms=latency_ms,
                    error=str(exc),
                )
                logger.warning(
                    "Lỗi HTTP %s %s (user=%s): %s",
                    method,
                    template,
                    username,
                    exc,
                )
                return None

            if response.status_code == 429:
                self._record(
                    module=module,
                    method=method,
                    path_template=template,
                    status=429,
                    latency_ms=latency_ms,
                    error="RATE_LIMITED",
                )
                if attempt < MAX_429_RETRIES:
                    backoff = 2 ** attempt
                    logger.warning(
                        "Gặp 429 tại %s %s (user=%s), đợi %ds rồi thử lại...",
                        method,
                        template,
                        username,
                        backoff,
                    )
                    time.sleep(backoff)
                    continue
                return response

            if response.status_code == 401 and not _skip_auth_retry and not _no_auth:
                self._record(
                    module=module,
                    method=method,
                    path_template=template,
                    status=401,
                    latency_ms=latency_ms,
                    error="UNAUTHORIZED",
                )
                self.token = None
                if self.refresh_access_token() or self.login():
                    return self.request(
                        method,
                        path,
                        path_template=template,
                        module=module,
                        _skip_auth_retry=True,
                        headers=base_headers,
                        **kwargs,
                    )
                return response

            error_msg = None if response.status_code < 400 else f"HTTP_{response.status_code}"
            self._record(
                module=module,
                method=method,
                path_template=template,
                status=response.status_code,
                latency_ms=latency_ms,
                error=error_msg,
            )
            return response

        return None

    def get(self, path: str, **kwargs: Any) -> httpx.Response | None:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> httpx.Response | None:
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs: Any) -> httpx.Response | None:
        return self.request("PUT", path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> httpx.Response | None:
        return self.request("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> httpx.Response | None:
        return self.request("DELETE", path, **kwargs)

    def close(self) -> None:
        """Xóa token/cookie và đóng httpx.Client."""
        self.clear_auth()
        self.client.close()
