"""Các action giả lập thuộc domain battle (2 mode MULTIPLE_CHOICE và TYPING qua STOMP)."""

from datetime import datetime, timezone
import random
import threading
import time
from typing import Any

from core.api_client import ApiClient
from core.logger import get_logger
from core.metrics import record_metric
from core.stomp_client import StompClient
from core.user_pool import UserPool
from modules.base import Action, Context

logger = get_logger("BATTLE_ACTIONS")

MAX_MATCH_SECONDS = 120.0
TERMINAL_EVENTS = {"match:finished", "match:cancelled"}


def _extract_data(response: Any) -> Any:
    """Trích xuất trường data từ ApiResponse nếu response thành công."""
    if response is None or response.status_code != 200:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    if not isinstance(payload, dict) or not payload.get("success"):
        return None
    return payload.get("data")


def _build_answer_payload(question: dict[str, Any], rand: random.Random) -> dict[str, Any] | None:
    """Tạo payload trả lời câu hỏi cho mode MULTIPLE_CHOICE hoặc TYPING."""
    match_id = question.get("matchId")
    question_id = question.get("questionId")
    mode = question.get("mode")
    if not match_id or not question_id:
        return None

    if mode == "MULTIPLE_CHOICE":
        options = question.get("options") or []
        if not options:
            return None
        chosen = rand.choice(options)
        return {
            "matchId": match_id,
            "questionId": question_id,
            "selectedOptionId": chosen.get("id"),
        }

    first_char = (question.get("firstChar") or "a").strip() or "a"
    answer_len = max(int(question.get("answerLength") or 4), 1)
    typed = first_char + ("a" * max(0, answer_len - len(first_char)))
    return {
        "matchId": match_id,
        "questionId": question_id,
        "typedAnswer": typed,
    }


def _player_loop(
    client: StompClient,
    done_event: threading.Event,
    rand_seed: int,
) -> None:
    """Vòng lặp nhận câu hỏi và gửi câu trả lời cho 1 người chơi."""
    rand = random.Random(rand_seed)
    deadline = time.monotonic() + MAX_MATCH_SECONDS

    while not done_event.is_set() and time.monotonic() < deadline:
        envelope = client.receive_event(timeout=0.5)
        if not envelope:
            continue

        event = envelope.get("event")
        data = envelope.get("data")

        if event in TERMINAL_EVENTS:
            done_event.set()
            return

        if event == "match:question" and isinstance(data, dict):
            time.sleep(rand.uniform(1.0, 3.0))
            if done_event.is_set():
                return
            payload = _build_answer_payload(data, rand)
            if payload is not None:
                client.send_json("/app/battle/answer", payload)


def play_match(ctx: Context) -> None:
    """Ghép 2 user qua phòng đấu STOMP và chơi hết 1 trận (MULTIPLE_CHOICE hoặc TYPING)."""
    if not ctx.api.token:
        return

    mode = ctx.rand.choice(["MULTIPLE_CHOICE", "TYPING"])
    pool = UserPool()
    opponent: dict[str, Any] | None = None
    opponent_api: ApiClient | None = None
    p1_stomp: StompClient | None = None
    p2_stomp: StompClient | None = None
    start = time.perf_counter()
    match_ok = False

    try:
        opponent = pool.acquire()
        if opponent is None or opponent.get("username") == ctx.user.get("username"):
            return

        opponent_api = ApiClient(proxy=ctx.api.proxy, user=opponent)
        if not opponent_api.login() or not opponent_api.token:
            pool.mark_failed_login(opponent)
            return
        pool.reset_failed_logins(opponent)

        p1_stomp = StompClient(ctx.api.token, proxy=ctx.api.proxy)
        p2_stomp = StompClient(opponent_api.token, proxy=ctx.api.proxy)
        if not p1_stomp.connect() or not p2_stomp.connect():
            return

        p1_stomp.subscribe("/user/queue/battle")
        p2_stomp.subscribe("/user/queue/battle")

        p1_stomp.send_json("/app/battle/room/create", {"mode": mode})

        room_code: str | None = None
        wait_until = time.monotonic() + 5.0
        while time.monotonic() < wait_until:
            envelope = p1_stomp.receive_event(timeout=0.5)
            if envelope and envelope.get("event") == "room:created":
                data = envelope.get("data") or {}
                room_code = data.get("roomCode")
                break

        if not room_code:
            return

        p2_stomp.send_json("/app/battle/room/join", {"roomCode": room_code})

        done_event = threading.Event()
        t1 = threading.Thread(
            target=_player_loop,
            args=(p1_stomp, done_event, ctx.rand.randint(1, 10_000_000)),
            daemon=True,
        )
        t2 = threading.Thread(
            target=_player_loop,
            args=(p2_stomp, done_event, ctx.rand.randint(1, 10_000_000)),
            daemon=True,
        )
        t1.start()
        t2.start()
        t1.join(timeout=MAX_MATCH_SECONDS + 5.0)
        t2.join(timeout=MAX_MATCH_SECONDS + 5.0)
        match_ok = done_event.is_set()
    except Exception as exc:
        logger.warning("Lỗi play_match (user=%s): %s", ctx.user.get("username"), exc)
    finally:
        if p1_stomp is not None:
            p1_stomp.close()
        if p2_stomp is not None:
            p2_stomp.close()
        if opponent_api is not None:
            opponent_api.close()
        if opponent is not None:
            try:
                pool.release(opponent)
            except Exception as exc:
                logger.warning("Lỗi nhả opponent %s: %s", opponent.get("username"), exc)
        pool.close()

        record_metric(
            {
                "ts": datetime.now(timezone.utc),
                "user": ctx.user.get("username", ""),
                "module": "battle",
                "method": "WS",
                "path_template": f"/ws/battle/{mode.lower()}",
                "status": 200 if match_ok else 500,
                "latency_ms": round((time.perf_counter() - start) * 1000, 2),
                "error": None if match_ok else "MATCH_INCOMPLETE",
                "proxy_ip": ctx.api.proxy.current_ip if ctx.api.proxy is not None else None,
            }
        )


def view_history(ctx: Context) -> None:
    """Xem thống kê thắng/thua và lịch sử đấu trường của user."""
    try:
        ctx.api.get("/battles/stats", path_template="/battles/stats", module="battle")
        hist_resp = ctx.api.get(
            "/battles/history",
            path_template="/battles/history",
            module="battle",
            params={"page": 0, "size": 10},
        )
        data = _extract_data(hist_resp)
        if not isinstance(data, dict):
            return
        content = data.get("content") or []
        if not content:
            return
        match_id = ctx.rand.choice(content).get("matchId") or ctx.rand.choice(content).get("id")
        if match_id:
            ctx.api.get(
                f"/battles/{match_id}",
                path_template="/battles/{id}",
                module="battle",
            )
    except Exception as exc:
        logger.warning("Lỗi view_history (user=%s): %s", ctx.user.get("username"), exc)


ACTIONS: list[Action] = [
    Action(name="battle.play_match", fn=play_match),
    Action(name="battle.view_history", fn=view_history),
]
