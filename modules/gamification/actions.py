"""Các action giả lập thuộc domain gamification (cấp độ và bảng xếp hạng)."""

from datetime import datetime, timedelta, timezone

from core.logger import get_logger
from modules.base import Action, Context

logger = get_logger("GAMIFICATION_ACTIONS")


def view_levels(ctx: Context) -> None:
    """Xem lộ trình các cấp độ (levels) trong hệ thống."""
    try:
        ctx.api.get(
            "/gamification/levels",
            path_template="/gamification/levels",
            module="gamification",
        )
    except Exception as exc:
        logger.warning("Lỗi view_levels (user=%s): %s", ctx.user.get("username"), exc)


def view_leaderboard(ctx: Context) -> None:
    """Xem bảng xếp hạng thời gian thực (WEEKLY hoặc MONTHLY)."""
    try:
        period_type = ctx.rand.choice(["WEEKLY", "MONTHLY"])
        ctx.api.get(
            "/gamification/leaderboards",
            path_template="/gamification/leaderboards",
            module="gamification",
            params={"periodType": period_type, "page": 0, "size": 20},
        )
    except Exception as exc:
        logger.warning("Lỗi view_leaderboard (user=%s): %s", ctx.user.get("username"), exc)


def view_leaderboard_history(ctx: Context) -> None:
    """Xem lịch sử bảng xếp hạng tuần trước hoặc tháng trước."""
    try:
        now = datetime.now(timezone.utc)
        if ctx.rand.random() < 0.7:
            period_type = "WEEKLY"
            prev_week = now - timedelta(days=7)
            period_key = prev_week.strftime("%G-W%V")
        else:
            period_type = "MONTHLY"
            first_of_month = now.replace(day=1)
            prev_month = first_of_month - timedelta(days=1)
            period_key = prev_month.strftime("%Y-%m")

        ctx.api.get(
            "/gamification/leaderboards/history",
            path_template="/gamification/leaderboards/history",
            module="gamification",
            params={"periodType": period_type, "periodKey": period_key, "page": 0, "size": 20},
        )
    except Exception as exc:
        logger.warning("Lỗi view_leaderboard_history (user=%s): %s", ctx.user.get("username"), exc)


ACTIONS: list[Action] = [
    Action(name="gamification.view_levels", fn=view_levels),
    Action(name="gamification.view_leaderboard", fn=view_leaderboard),
    Action(name="gamification.view_leaderboard_history", fn=view_leaderboard_history),
]
