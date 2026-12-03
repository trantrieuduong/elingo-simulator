"""Điều phối một session cho một user."""

import random
import threading
import time
from typing import Any

import config
from core.api_client import ApiClient
from core.logger import get_logger
from core.proxy import ProxySlot
from modules.auth.actions import ACTIONS as AUTH_ACTIONS
from modules.base import Action, Context
from modules.battle.actions import ACTIONS as BATTLE_ACTIONS
from modules.community.actions import ACTIONS as COMMUNITY_ACTIONS
from modules.gamification.actions import ACTIONS as GAMIFICATION_ACTIONS
from modules.learning.actions import ACTIONS as LEARNING_ACTIONS
from modules.premium.actions import ACTIONS as PREMIUM_ACTIONS
from modules.report.actions import ACTIONS as REPORT_ACTIONS
from modules.speaking.actions import ACTIONS as SPEAKING_ACTIONS
from modules.vocabulary.actions import ACTIONS as VOCABULARY_ACTIONS

logger = get_logger("SESSION")

ALL_ACTIONS: list[Action] = [
    *AUTH_ACTIONS,
    *VOCABULARY_ACTIONS,
    *LEARNING_ACTIONS,
    *SPEAKING_ACTIONS,
    *COMMUNITY_ACTIONS,
    *GAMIFICATION_ACTIONS,
    *BATTLE_ACTIONS,
    *PREMIUM_ACTIONS,
    *REPORT_ACTIONS,
]


def _sleep_interruptible(seconds: float, stop_event: threading.Event | None) -> None:
    """Ngủ một khoảng thời gian nhưng thức dậy ngay khi có tín hiệu dừng."""
    if stop_event is not None:
        stop_event.wait(timeout=seconds)
    else:
        time.sleep(seconds)


def run_session(
    user: dict[str, Any],
    proxy: ProxySlot | None,
    worker_name: str = "WORKER",
    stop_event: threading.Event | None = None,
) -> bool:
    """Đăng nhập và thực thi các action theo trọng số trong một session."""
    username = user.get("username", "")
    rand = random.Random()

    with ApiClient(proxy=proxy, user=user) as api:
        if not api.login():
            return False

        logger.info("[%s] Bắt đầu session (user=%s)", worker_name, username)
        ctx = Context(api=api, user=user, rand=rand)

        actions_min = int(config.SESSION.get("actions_min", 5))
        actions_max = int(config.SESSION.get("actions_max", 20))
        sleep_min = float(config.SESSION.get("sleep_min", 1.0))
        sleep_max = float(config.SESSION.get("sleep_max", 5.0))

        rounds = rand.randint(actions_min, actions_max)
        for _ in range(rounds):
            if stop_event is not None and stop_event.is_set():
                break

            shuffled_actions = list(ALL_ACTIONS)
            rand.shuffle(shuffled_actions)

            for action in shuffled_actions:
                if stop_event is not None and stop_event.is_set():
                    break

                weight = float(config.WEIGHTS.get(action.name, 0))
                if rand.random() < weight:
                    logger.info("[%s] user=%s action=%s", worker_name, username, action.name)
                    action.fn(ctx)
                    _sleep_interruptible(rand.uniform(sleep_min, sleep_max), stop_event)

        if stop_event is None or not stop_event.is_set():
            api.logout()
        logger.info("[%s] Kết thúc session (user=%s)", worker_name, username)
        return True
