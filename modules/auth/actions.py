"""Các action thuộc domain auth."""

from core.logger import get_logger
from modules.base import Action, Context

logger = get_logger("AUTH_ACTIONS")


def refresh_token(ctx: Context) -> None:
    """Làm mới accessToken thông qua refresh_token cookie hiện tại."""
    ok = ctx.api.refresh_access_token()
    if not ok:
        logger.debug("Refresh token không thành công (user=%s)", ctx.user.get("username"))


ACTIONS: list[Action] = [
    Action(name="auth.refresh_token", fn=refresh_token),
]
