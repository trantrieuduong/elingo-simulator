"""Các action giả lập thuộc domain speaking (REST lobby/history và STOMP room session)."""

from datetime import datetime, timezone
import time
from typing import Any

from core.api_client import ApiClient
from core.logger import get_logger
from core.metrics import record_metric
from core.stomp_client import StompClient
from core.user_pool import UserPool
from modules.base import Action, Context

logger = get_logger("SPEAKING_ACTIONS")

SAMPLE_TOPICS: tuple[str, ...] = (
    "Daily routines and habits",
    "Travel experiences and favorite places",
    "Technology in everyday life",
    "Movies, books, and music",
    "Career and study goals",
    "Healthy lifestyle and hobbies",
)

SAMPLE_CHATS: tuple[str, ...] = (
    "Hello everyone, nice to meet you!",
    "Can you hear me clearly?",
    "That is an interesting point.",
    "How long have you been practicing English?",
    "Thanks for practicing together today!",
)


def _extract_data(response: Any) -> Any:
    """Trích xuất trường data từ ApiResponse nếu response hợp lệ."""
    if response is None or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    if not isinstance(payload, dict) or not payload.get("success"):
        return None
    return payload.get("data")


def _wait_for_room_created(client: StompClient, timeout_seconds: float = 10.0) -> str | None:
    """Chờ event room:created từ server để lấy roomCode."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        envelope = client.receive_event(timeout=0.5)
        if not envelope:
            continue
        event = envelope.get("event")
        data = envelope.get("data")
        if event == "room:created" and isinstance(data, dict):
            room_code = data.get("roomCode")
            if isinstance(room_code, str) and room_code:
                return room_code
        if event == "error":
            return None
    return None


def browse_rooms(ctx: Context) -> None:
    """Xem danh sách phòng speaking đang mở và chi tiết 1 phòng nếu có."""
    try:
        resp = ctx.api.get(
            "/speaking-rooms",
            path_template="/speaking-rooms",
            module="speaking",
            params={"page": 0, "size": 10},
        )
        data = _extract_data(resp)
        if not isinstance(data, dict):
            return
        content = data.get("content") or []
        if not content:
            return
        room = ctx.rand.choice(content)
        room_code = room.get("roomCode") if isinstance(room, dict) else None
        if room_code:
            ctx.api.get(
                f"/speaking-rooms/{room_code}",
                path_template="/speaking-rooms/{roomCode}",
                module="speaking",
            )
    except Exception as exc:
        logger.warning("Lỗi browse_rooms (user=%s): %s", ctx.user.get("username"), exc)


def view_history(ctx: Context) -> None:
    """Xem tổng quan và lịch sử tham gia phòng speaking của user."""
    try:
        ctx.api.get(
            "/speaking-rooms/history/summary",
            path_template="/speaking-rooms/history/summary",
            module="speaking",
        )
        ctx.api.get(
            "/speaking-rooms/history",
            path_template="/speaking-rooms/history",
            module="speaking",
            params={"page": 0, "size": 10},
        )
    except Exception as exc:
        logger.warning("Lỗi view_history (user=%s): %s", ctx.user.get("username"), exc)


def practice_session(ctx: Context) -> None:
    """Tạo phòng speaking, ghép thêm 1 peer qua STOMP, tương tác mic/chat rồi kết thúc phòng."""
    if not ctx.api.token:
        return

    pool = UserPool()
    peer: dict[str, Any] | None = None
    peer_api: ApiClient | None = None
    host_stomp: StompClient | None = None
    peer_stomp: StompClient | None = None
    start = time.perf_counter()
    session_ok = False

    try:
        ctx.api.get(
            "/speaking-rooms/ice-config",
            path_template="/speaking-rooms/ice-config",
            module="speaking",
        )

        peer = pool.acquire()
        if peer is None or peer.get("username") == ctx.user.get("username"):
            return

        peer_api = ApiClient(proxy=ctx.api.proxy, user=peer)
        if not peer_api.login() or not peer_api.token:
            pool.mark_failed_login(peer)
            return
        pool.reset_failed_logins(peer)

        host_stomp = StompClient(ctx.api.token, proxy=ctx.api.proxy)
        peer_stomp = StompClient(peer_api.token, proxy=ctx.api.proxy)
        if not host_stomp.connect() or not peer_stomp.connect():
            logger.warning("Không thể kết nối STOMP speaking (user=%s)", ctx.user.get("username"))
            return

        host_stomp.subscribe("/user/queue/speaking")
        peer_stomp.subscribe("/user/queue/speaking")
        time.sleep(0.2)

        host_stomp.send_json(
            "/app/speaking/create",
            {
                "topic": ctx.rand.choice(SAMPLE_TOPICS),
                "maxParticipants": ctx.rand.choice([2, 3, 4]),
                "isPrivate": False,
            },
        )
        room_code = _wait_for_room_created(host_stomp, timeout_seconds=10.0)
        if not room_code:
            return

        host_stomp.send_json("/app/speaking/join", {"roomCode": room_code})
        time.sleep(0.3)
        peer_stomp.send_json("/app/speaking/join", {"roomCode": room_code})
        time.sleep(0.5)

        # Giả lập phiên nói ngắn với bật/tắt mic và gửi tin nhắn chat
        host_stomp.send_json("/app/speaking/mic", {"roomCode": room_code, "muted": False})
        peer_stomp.send_json("/app/speaking/mic", {"roomCode": room_code, "muted": False})
        host_stomp.send_json(
            "/app/speaking/chat",
            {"roomCode": room_code, "text": ctx.rand.choice(SAMPLE_CHATS)},
        )

        time.sleep(ctx.rand.uniform(3.0, 7.0))

        peer_stomp.send_json(
            "/app/speaking/chat",
            {"roomCode": room_code, "text": ctx.rand.choice(SAMPLE_CHATS)},
        )
        time.sleep(ctx.rand.uniform(2.0, 5.0))

        peer_stomp.send_json("/app/speaking/mic", {"roomCode": room_code, "muted": True})
        peer_stomp.send_json("/app/speaking/leave", {})
        time.sleep(0.3)
        host_stomp.send_json("/app/speaking/end", {"roomCode": room_code})
        time.sleep(0.3)
        session_ok = True
    except Exception as exc:
        logger.warning("Lỗi practice_session (user=%s): %s", ctx.user.get("username"), exc)
    finally:
        if peer_stomp is not None:
            peer_stomp.close()
        if host_stomp is not None:
            host_stomp.close()
        if peer_api is not None:
            peer_api.close()
        if peer is not None:
            try:
                pool.release(peer)
            except Exception as exc:
                logger.warning("Lỗi nhả peer %s: %s", peer.get("username"), exc)
        pool.close()

        record_metric(
            {
                "ts": datetime.now(timezone.utc),
                "user": ctx.user.get("username", ""),
                "module": "speaking",
                "method": "WS",
                "path_template": "/ws/speaking/session",
                "status": 200 if session_ok else 500,
                "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                "error": None if session_ok else "SPEAKING_SESSION_INCOMPLETE",
                "proxy_ip": ctx.api.proxy.current_ip if ctx.api.proxy is not None else None,
            }
        )


ACTIONS: list[Action] = [
    Action(name="speaking.browse_rooms", fn=browse_rooms),
    Action(name="speaking.view_history", fn=view_history),
    Action(name="speaking.practice_session", fn=practice_session),
]
