"""Các action giả lập thuộc domain premium (gói cước, checkout, webhook SePay giả lập)."""

import hashlib
import hmac
import json
import time
from typing import Any

import config
from core.logger import get_logger
from modules.base import Action, Context

logger = get_logger("PREMIUM_ACTIONS")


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


def _send_fake_sepay_webhook(
    ctx: Context,
    ref_code: str,
    amount: Any,
) -> None:
    """Bắn webhook SePay giả lập với chữ ký HMAC-SHA256 đúng chuẩn backend."""
    secret_key = config.SEPAY_SECRET_KEY.strip()
    if not secret_key:
        logger.warning("Chưa cấu hình SEPAY_SECRET_KEY, bỏ qua bắn webhook giả lập.")
        return

    webhook_target = config.SEPAY_WEBHOOK_URL.strip()
    if not webhook_target:
        logger.warning("Chưa cấu hình SEPAY_WEBHOOK_URL, bỏ qua bắn webhook giả lập.")
        return

    payload = {
        "id": ctx.rand.randint(10_000_000, 99_999_999),
        "transferType": "in",
        "transferAmount": amount,
        "code": ref_code,
        "content": f"Thanh toan goi Premium {ref_code}",
    }
    raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    timestamp = str(int(time.time()))
    payload_to_sign = f"{timestamp}.{raw_body}"
    digest = hmac.new(
        secret_key.encode("utf-8"),
        payload_to_sign.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    ctx.api.post(
        webhook_target,
        path_template="/webhooks/payments/{provider_code}",
        module="premium",
        _no_auth=True,
        content=raw_body.encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-SePay-Timestamp": timestamp,
            "X-SePay-Signature": f"sha256={digest}",
        },
    )


def view_plans(ctx: Context) -> None:
    """Xem danh sách các gói Premium đang mở bán."""
    try:
        ctx.api.get("/premium/plans", path_template="/premium/plans", module="premium")
    except Exception as exc:
        logger.warning("Lỗi view_plans (user=%s): %s", ctx.user.get("username"), exc)


def view_subscription(ctx: Context) -> None:
    """Xem thông tin gói Premium hiện tại của user."""
    try:
        ctx.api.get(
            "/premium/subscriptions",
            path_template="/premium/subscriptions",
            module="premium",
        )
    except Exception as exc:
        logger.warning("Lỗi view_subscription (user=%s): %s", ctx.user.get("username"), exc)


def view_transactions(ctx: Context) -> None:
    """Xem lịch sử giao dịch thanh toán của user."""
    try:
        ctx.api.get(
            "/premium/transactions",
            path_template="/premium/transactions",
            module="premium",
            params={"page": 0, "size": 10},
        )
    except Exception as exc:
        logger.warning("Lỗi view_transactions (user=%s): %s", ctx.user.get("username"), exc)


def create_transaction(ctx: Context) -> None:
    """Tạo giao dịch checkout và giả lập webhook SePay (20% bỏ qua để tạo đơn PENDING)."""
    try:
        plans_resp = ctx.api.get(
            "/premium/plans",
            path_template="/premium/plans",
            module="premium",
        )
        plans = _extract_data(plans_resp)
        if not isinstance(plans, list) or not plans:
            return

        plan = ctx.rand.choice(plans)
        plan_id = plan.get("id")
        if not plan_id:
            return

        checkout_resp = ctx.api.post(
            "/premium/checkout",
            path_template="/premium/checkout",
            module="premium",
            json={"planId": plan_id},
        )
        checkout = _extract_data(checkout_resp)
        if not isinstance(checkout, dict):
            return

        transaction_id = checkout.get("transactionId")
        ref_code = checkout.get("providerRefCode")
        amount = checkout.get("amount")
        if not transaction_id or not ref_code or amount is None:
            return

        time.sleep(ctx.rand.uniform(2.0, 5.0))

        # 20% không bắn webhook để có giao dịch PENDING bị hủy do quá hạn
        if ctx.rand.random() >= 0.20:
            _send_fake_sepay_webhook(ctx, ref_code=ref_code, amount=amount)

        ctx.api.get(
            f"/premium/transactions/{transaction_id}",
            path_template="/premium/transactions/{id}",
            module="premium",
        )
    except Exception as exc:
        logger.warning("Lỗi create_transaction (user=%s): %s", ctx.user.get("username"), exc)


ACTIONS: list[Action] = [
    Action(name="premium.view_plans", fn=view_plans),
    Action(name="premium.view_subscription", fn=view_subscription),
    Action(name="premium.view_transactions", fn=view_transactions),
    Action(name="premium.create_transaction", fn=create_transaction),
]
